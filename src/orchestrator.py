"""
MADO - Multi-Agent Dev Orchestrator
Master orchestrator: coordinates specialized agents in a reasoning pipeline.

Onboarding flow:
  1. CodeAnalyzer → structure & anti-pattern detection
  2. SecurityScanner → vulnerability scan
  3. Refactor → synthesizes findings into an action plan

Agents run in parallel where possible, serial where there are dependencies.
"""

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

from .llm import LLMClient, TokenTracker
from .agents import (
    CodeAnalyzerAgent,
    SecurityScannerAgent,
    RefactorAgent,
    AgentReport,
)

logger = logging.getLogger("mado.orchestrator")


@dataclass
class PipelineResult:
    """Aggregated result from a full multi-agent pipeline run."""
    status: str                          # ok | warning | error
    repo_path: str
    files_analyzed: int
    agent_reports: dict[str, AgentReport] = field(default_factory=dict)
    consolidated_plan: list[dict] = field(default_factory=list)
    total_tokens: int = 0
    elapsed_seconds: float = 0.0
    summary: str = ""

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "repo": self.repo_path,
            "files_analyzed": self.files_analyzed,
            "agents": {name: r.to_dict() for name, r in self.agent_reports.items()},
            "consolidated_plan": self.consolidated_plan,
            "total_tokens": self.total_tokens,
            "elapsed_seconds": round(self.elapsed_seconds, 1),
            "summary": self.summary,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)


class Orchestrator:
    """
    Coordinates multi-agent analysis pipeline.

    Capabilities:
    - Parallel execution of independent agents (Analyzer + Security)
    - Sequential dependency (Refactor depends on both)
    - Token budget tracking
    - Per-file and repo-wide modes
    """

    def __init__(
        self,
        llm: LLMClient,
        max_parallel: int = 5,
        max_rounds: int = 50,
        token_budget: Optional[int] = None,
    ):
        self.llm = llm
        self.tracker = llm.tracker
        self.max_parallel = max_parallel
        self.max_rounds = max_rounds
        self.token_budget = token_budget or 8_000_000  # 8M default daily budget
        self._round = 0

    def analyze_file(
        self,
        file_path: str,
        code: str,
        language: str = "python",
    ) -> PipelineResult:
        """Run full multi-agent pipeline on a single file."""
        t0 = time.time()
        tokens_before = self.tracker.total_tokens
        context = {"file_path": file_path, "code": code, "language": language}

        logger.info(f"=== Pipeline start: {file_path} ({len(code):,} chars) ===")

        # Phase 1: Parallel — Analyzer + Security Scanner
        analyzer = CodeAnalyzerAgent(self.llm, self.tracker)
        scanner = SecurityScannerAgent(self.llm, self.tracker)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_analyzer = pool.submit(analyzer.run, context)
            f_scanner = pool.submit(scanner.run, context)
            report_analyzer = f_analyzer.result()
            report_security = f_scanner.result()

        logger.info(
            f"Phase 1 complete | analyzer={report_analyzer.status} "
            f"security={report_security.status}"
        )

        # Phase 2: Sequential — Refactor (consumes analyzer + scanner findings)
        all_issues = report_analyzer.findings + report_security.findings
        refactor_context = {**context, "issues": all_issues}
        refactor = RefactorAgent(self.llm, self.tracker)
        report_refactor = refactor.run(refactor_context)

        logger.info(f"Phase 2 complete | refactor: {len(report_refactor.findings)} items")

        # Phase 3: Consolidate
        self._round += 1
        total_tokens = self.tracker.total_tokens - tokens_before

        # Determine overall status
        statuses = [report_analyzer.status, report_security.status, report_refactor.status]
        if "error" in statuses:
            overall = "error"
        elif "warning" in statuses:
            overall = "warning"
        else:
            overall = "ok"

        # Build consolidated plan
        consolidated = self._build_consolidated_plan(
            report_analyzer, report_security, report_refactor
        )

        result = PipelineResult(
            status=overall,
            repo_path=file_path,
            files_analyzed=1,
            agent_reports={
                "analyzer": report_analyzer,
                "security": report_security,
                "refactor": report_refactor,
            },
            consolidated_plan=consolidated,
            total_tokens=total_tokens,
            elapsed_seconds=time.time() - t0,
            summary=self._summarize(overall, report_analyzer, report_security, report_refactor),
        )

        logger.info(
            f"Pipeline done | {result.status} | {total_tokens:,} tokens "
            f"in {result.elapsed_seconds:.1f}s | "
            f"{len(consolidated)} action items"
        )
        return result

    def analyze_files(
        self,
        files: dict[str, str],   # {filepath: code}
        language: str = "python",
    ) -> list[PipelineResult]:
        """Run pipeline on multiple files with concurrency control."""
        results = []
        with ThreadPoolExecutor(max_workers=self.max_parallel) as pool:
            futures = {
                pool.submit(self.analyze_file, path, code, language): path
                for path, code in files.items()
            }
            for future in as_completed(futures):
                path = futures[future]
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    logger.error(f"Pipeline failed for {path}: {e}")
        return results

    def _build_consolidated_plan(
        self,
        analyzer: AgentReport,
        security: AgentReport,
        refactor: AgentReport,
    ) -> list[dict]:
        """Merge all agent findings into a prioritized action plan."""
        items = []

        # Security findings take priority
        for f in security.findings:
            items.append({
                "priority": "P0" if f.get("severity") == "critical" else "P1",
                "category": "security",
                "source": f"security-scanner",
                "description": f"{f.get('type', '?')}: {f.get('description', '')}",
                "action": f.get("remediation", ""),
                "cwe": f.get("cwe", ""),
            })

        # Analyzer findings
        for f in analyzer.findings:
            sev = f.get("severity", "medium")
            items.append({
                "priority": "P1" if sev == "high" else "P2",
                "category": "code-quality",
                "source": "analyzer",
                "description": f"{f.get('type', '?')}: {f.get('description', str(f))}",
                "action": f.get("fix", f.get("suggestion", "")),
            })

        # Refactor plan items
        for r in refactor.findings:
            items.append({
                "priority": "P2" if r.get("risk") == "low" else "P1",
                "category": "refactor",
                "source": "refactor",
                "description": f"[{r.get('id', '?')}] {r.get('title', '')}: {r.get('rationale', '')}",
                "action": f"Before: {r.get('before_snippet', 'N/A')[:100]}\nAfter: {r.get('after_snippet', 'N/A')[:100]}",
            })

        # Sort: P0 > P1 > P2
        priority_order = {"P0": 0, "P1": 1, "P2": 2}
        items.sort(key=lambda x: priority_order.get(x["priority"], 9))
        return items

    def _summarize(
        self,
        status: str,
        analyzer: AgentReport,
        security: AgentReport,
        refactor: AgentReport,
    ) -> str:
        parts = []
        if analyzer.findings:
            parts.append(f"代码分析发现 {len(analyzer.findings)} 个问题")
        if security.findings:
            criticals = sum(1 for f in security.findings if f.get("severity") == "critical")
            if criticals:
                parts.append(f"安全扫描发现 {criticals} 个严重漏洞")
            else:
                parts.append(f"安全扫描发现 {len(security.findings)} 个隐患")
        if refactor.findings:
            parts.append(f"生成 {len(refactor.findings)} 条重构建议")
        if not parts:
            parts.append("未发现关键问题")
        return "；".join(parts)
