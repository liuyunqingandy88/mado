"""
MADO - Agent base class and specialized agents.
Each agent has a specific role in the multi-agent pipeline.
"""

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional

from ..llm import LLMClient, LLMResponse, TokenTracker

logger = logging.getLogger("mado.agents")


@dataclass
class AgentReport:
    """Standardized report from any agent in the pipeline."""
    agent_name: str
    status: str              # ok | warning | error
    summary: str
    findings: list[dict] = field(default_factory=list)
    raw_output: str = ""
    tokens_used: int = 0
    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "agent": self.agent_name,
            "status": self.status,
            "summary": self.summary,
            "findings": self.findings,
            "tokens": self.tokens_used,
            "recommendations": self.recommendations,
        }


class BaseAgent(ABC):
    """Abstract base for all specialized agents."""

    name: str = "base"
    description: str = ""

    def __init__(self, llm: LLMClient, tracker: Optional[TokenTracker] = None):
        self.llm = llm
        self.tracker = tracker or llm.tracker

    @abstractmethod
    def build_prompt(self, context: dict) -> tuple[str, list[dict]]:
        """Build system prompt and messages for this agent's task."""
        ...

    def run(self, context: dict) -> AgentReport:
        """Execute the agent's task and return a structured report."""
        system, messages = self.build_prompt(context)
        tokens_before = self.tracker.total_tokens

        try:
            resp = self.llm.chat(system=system, messages=messages)
            tokens_used = self.tracker.total_tokens - tokens_before
            return self._parse_response(resp, tokens_used)
        except Exception as e:
            logger.error(f"[{self.name}] failed: {e}")
            return AgentReport(
                agent_name=self.name,
                status="error",
                summary=f"Agent execution failed: {e}",
                tokens_used=self.tracker.total_tokens - tokens_before,
            )

    @abstractmethod
    def _parse_response(self, resp: LLMResponse, tokens_used: int) -> AgentReport:
        """Parse raw LLM output into a structured report."""
        ...

    def _try_parse_json(self, text: str) -> dict:
        """Extract JSON block from LLM output if present."""
        if "```json" in text:
            start = text.index("```json") + 7
            end = text.index("```", start)
            text = text[start:end]
        elif "```" in text:
            start = text.index("```") + 3
            end = text.index("```", start)
            text = text[start:end]
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text}


class CodeAnalyzerAgent(BaseAgent):
    """Analyzes code structure, complexity, and anti-patterns."""

    name = "code-analyzer"
    description = "Scans codebase for structure, complexity hotspots, and anti-patterns"

    def build_prompt(self, context: dict) -> tuple[str, list[dict]]:
        code_snippet = context.get("code", "")
        language = context.get("language", "python")
        file_path = context.get("file_path", "unknown")

        system = f"""You are a senior code review specialist. Analyze the provided {language} code.

Report your findings as JSON:
{{
  "overall_score": "A-F letter grade",
  "complexity": {{"cyclomatic": <int>, "cognitive_load": "low|medium|high"}},
  "anti_patterns": [{{"type": "...", "location": "line ~N", "severity": "low|medium|high", "fix": "..."}}],
  "structure_issues": [{{"issue": "...", "suggestion": "..."}}],
  "strengths": ["...", "..."],
  "summary": "one paragraph assessment"
}}

Be specific. Reference actual line patterns. Focus on actionable findings."""

        messages = [{"role": "user", "content": f"File: {file_path}\n\nCode:\n```{language}\n{code_snippet[:80000]}\n```"}]
        return system, messages

    def _parse_response(self, resp: LLMResponse, tokens_used: int) -> AgentReport:
        data = self._try_parse_json(resp.content)
        findings = data.get("anti_patterns", []) + data.get("structure_issues", [])
        return AgentReport(
            agent_name=self.name,
            status="ok",
            summary=data.get("summary", resp.content[:200]),
            findings=findings,
            raw_output=resp.content,
            tokens_used=tokens_used,
            recommendations=[f.get("fix", "") or f.get("suggestion", "") for f in findings if f.get("fix") or f.get("suggestion")],
        )


class SecurityScannerAgent(BaseAgent):
    """Scans code for security vulnerabilities."""

    name = "security-scanner"
    description = "Detects OWASP Top 10 vulnerabilities and hardcoded secrets"

    VULN_PATTERNS = [
        ("sql_injection", "SQL注入", "string concatenation in SQL queries, unparameterized queries"),
        ("xss", "跨站脚本", "unescaped user input in HTML/JS output"),
        ("hardcoded_secrets", "硬编码密钥", "API keys, passwords, tokens in source code"),
        ("path_traversal", "路径遍历", "unsanitized file paths from user input"),
        ("insecure_deps", "不安全依赖", "known vulnerable library versions, unpinned dependencies"),
        ("missing_auth", "认证缺失", "endpoints without proper auth checks"),
    ]

    def build_prompt(self, context: dict) -> tuple[str, list[dict]]:
        code = context.get("code", "")
        language = context.get("language", "python")
        file_path = context.get("file_path", "unknown")
        rules_desc = "\n".join(f"- {n}: {d}" for n, d, _ in self.VULN_PATTERNS)

        system = f"""You are an application security engineer. Scan the code for these vulnerability types:

{rules_desc}

Return JSON:
{{
  "vulnerabilities": [
    {{
      "type": "<vuln type>",
      "severity": "critical|high|medium|low",
      "line_hint": "approximate location",
      "description": "what is wrong",
      "remediation": "specific fix",
      "cwe": "CWE-XXX if applicable"
    }}
  ],
  "security_score": "A+ to F",
  "summary": "overall security assessment"
}}

Be thorough. Do NOT flag false positives. Only report real issues."""

        messages = [{"role": "user", "content": f"File: {file_path}\n```{language}\n{code[:80000]}\n```"}]
        return system, messages

    def _parse_response(self, resp: LLMResponse, tokens_used: int) -> AgentReport:
        data = self._try_parse_json(resp.content)
        vulns = data.get("vulnerabilities", [])
        criticals = [v for v in vulns if v.get("severity") == "critical"]
        status = "error" if criticals else ("warning" if vulns else "ok")
        return AgentReport(
            agent_name=self.name,
            status=status,
            summary=data.get("summary", resp.content[:200]),
            findings=vulns,
            raw_output=resp.content,
            tokens_used=tokens_used,
            recommendations=[v.get("remediation", "") for v in vulns],
        )


class RefactorAgent(BaseAgent):
    """Generates refactoring plans and code diffs."""

    name = "refactor"
    description = "Produces concrete refactoring plans and unified diffs"

    def build_prompt(self, context: dict) -> tuple[str, list[dict]]:
        code = context.get("code", "")
        language = context.get("language", "python")
        file_path = context.get("file_path", "unknown")
        issues = context.get("issues", [])

        issues_text = "\n".join(
            f"- [{i.get('type', '?')}] {i.get('description', str(i))} → {i.get('fix', i.get('suggestion', 'N/A'))}"
            for i in issues
        ) if issues else "No specific issues provided — suggest general improvements."

        system = f"""You are an expert {language} refactoring engineer. Given the code and identified issues, produce a refactoring plan.

Return JSON:
{{
  "refactoring_plan": [
    {{
      "id": "R1",
      "title": "short description",
      "rationale": "why this change",
      "before_snippet": "key lines before",
      "after_snippet": "key lines after",
      "risk": "low|medium|high",
      "test_required": true/false
    }}
  ],
  "estimated_effort": "small|medium|large",
  "breaking_changes": true/false,
  "summary": "what the refactoring achieves"
}}

Be precise. Each item must reference specific lines or patterns."""

        messages = [{
            "role": "user",
            "content": f"File: {file_path}\nIdentified Issues:\n{issues_text}\n\nCode:\n```{language}\n{code[:60000]}\n```"
        }]
        return system, messages

    def _parse_response(self, resp: LLMResponse, tokens_used: int) -> AgentReport:
        data = self._try_parse_json(resp.content)
        plan = data.get("refactoring_plan", [])
        high_risk = [p for p in plan if p.get("risk") == "high"]
        status = "warning" if high_risk else "ok"
        return AgentReport(
            agent_name=self.name,
            status=status,
            summary=data.get("summary", resp.content[:200]),
            findings=plan,
            raw_output=resp.content,
            tokens_used=tokens_used,
            recommendations=[f"[{p.get('id', '?')}] {p.get('title', '')}" for p in plan],
        )
