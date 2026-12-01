"""Phase 3 Multi-Agent Orchestrator.

Pipeline:
1. Validate project & target
2. Repository Context Agent (deterministic, Phase 2 engine)
3. Cost/size check
4. Logic Analysis Agent (LLM)
5. Deterministic LineVerifier
6. Finding Reviewer Agent (LLM, independent)
7. Consolidate duplicates & filter rejected findings
8. Persist findings & run records
9. Stream results via WsManager
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from pathlib import Path

from app.agents.context_agent import RepositoryContextAgent
from app.agents.line_verifier import LineVerifier
from app.agents.logic_agent import LogicAnalysisAgent
from app.agents.reviewer_agent import FindingReviewerAgent
from app.context_engine.coordinator import WsManager
from app.models.context_schemas import AnalysisScope
from app.models.finding_schemas import (
    AgentExecRecord,
    AnalysisRunRequest,
    AnalysisRunResponse,
    AnalysisSummary,
    Finding,
    RawFinding,
    WorkflowStatus,
)
from app.models.risk_schemas import RunApprovalSummary
from app.services.approval_service import ApprovalService
from app.services.database import DatabaseService

logger = logging.getLogger(__name__)


class Phase3Orchestrator:
    """Coordinates the multi-agent pipeline for logic bug detection."""

    def __init__(
        self,
        context_agent: RepositoryContextAgent,
        logic_agent: LogicAnalysisAgent,
        db: DatabaseService,
        ws_manager: WsManager,
        approval_service: ApprovalService | None = None,
    ) -> None:
        self.context_agent = context_agent
        self.logic_agent = logic_agent
        self.db = db
        self.ws_manager = ws_manager
        self.approval_service = approval_service

    async def execute_run(
        self,
        run_id: str,
        project_root: Path,
        request: AnalysisRunRequest,
        provider_name: str,
        model_name: str,
    ) -> AnalysisRunResponse:
        started_at = datetime.now(UTC)
        start_time_monotonic = time.monotonic()
        scope_str: AnalysisScope = request.scope  # type: ignore[assignment]
        if scope_str not in {"current_file", "modified_files", "staged_files", "entire_project"}:
            scope_str = "modified_files"

        agent_records: list[AgentExecRecord] = []
        findings: list[Finding] = []
        rejected_findings: list[Finding] = []
        errors: list[str] = []
        workflow_status: WorkflowStatus = "running"

        # Broadcast analysis started
        await self.ws_manager.broadcast({
            "type": "analysis_started",
            "run_id": run_id,
            "scope": scope_str,
            "timestamp": started_at.isoformat(),
        })

        # Update initial run in DB
        self.db.update_analysis_run(
            run_id=run_id,
            status="running",
            started_at=started_at.isoformat(),
        )

        # -------------------------------------------------------------
        # Stage 1: Repository Context Agent (deterministic)
        # -------------------------------------------------------------
        t0 = time.monotonic()
        await self.ws_manager.broadcast({
            "type": "agent_started",
            "run_id": run_id,
            "stage_id": "repository_context",
            "agent_name": "Repository Context Agent",
        })

        context_record = AgentExecRecord(
            agent_id="repository_context_agent_v1",
            stage_id="repository_context",
            status="running",
            started_at=datetime.now(UTC),
        )

        try:
            context_report = await self.context_agent.run(
                project_root=project_root,
                scope=scope_str,
                target_file=request.target_file,
                target_symbol=request.target_symbol,
                unsaved_paths=request.unsaved_paths,
                unsaved_contents=request.unsaved_contents,
            )
            context_duration = int((time.monotonic() - t0) * 1000)
            context_record.status = "completed"
            context_record.completed_at = datetime.now(UTC)
            context_record.duration_ms = context_duration
            context_record.stats = {
                "items_retrieved": len(context_report.context_pack.related_context),
                "chars": context_report.cost_estimate.estimated_chars,
                "tokens": context_report.cost_estimate.estimated_tokens,
            }
            agent_records.append(context_record)

            await self.ws_manager.broadcast({
                "type": "agent_completed",
                "run_id": run_id,
                "stage_id": "repository_context",
                "duration_ms": context_duration,
                "stats": context_record.stats,
            })
        except Exception as exc:
            context_duration = int((time.monotonic() - t0) * 1000)
            context_record.status = "failed"
            context_record.completed_at = datetime.now(UTC)
            context_record.duration_ms = context_duration
            context_record.error = str(exc)
            agent_records.append(context_record)
            errors.append(f"Repository context retrieval failed: {exc}")

            await self.ws_manager.broadcast({
                "type": "agent_failed",
                "run_id": run_id,
                "stage_id": "repository_context",
                "error": str(exc),
            })
            return self._finalize_run(
                run_id=run_id,
                project_root=project_root,
                scope=scope_str,
                status="failed",
                started_at=started_at,
                start_time_monotonic=start_time_monotonic,
                agent_records=agent_records,
                findings=[],
                rejected_findings=[],
                errors=errors,
                provider_name=provider_name,
                model_name=model_name,
                items_retrieved=0,
            )

        # Check cost/size limits
        if not context_report.cost_estimate.within_limits:
            err_msg = (
                context_report.cost_estimate.limit_reason
                or "Analysis scope exceeds size limits."
            )
            errors.append(err_msg)
            return self._finalize_run(
                run_id=run_id,
                project_root=project_root,
                scope=scope_str,
                status="failed",
                started_at=started_at,
                start_time_monotonic=start_time_monotonic,
                agent_records=agent_records,
                findings=[],
                rejected_findings=[],
                errors=errors,
                provider_name=provider_name,
                model_name=model_name,
                items_retrieved=len(context_report.context_pack.related_context),
            )

        # -------------------------------------------------------------
        # Stage 2: Logic Analysis Agent (LLM)
        # -------------------------------------------------------------
        t0 = time.monotonic()
        await self.ws_manager.broadcast({
            "type": "agent_started",
            "run_id": run_id,
            "stage_id": "logic_analysis",
            "agent_name": "Logic Analysis Agent",
        })

        logic_record = AgentExecRecord(
            agent_id="logic_analysis_agent_v1",
            stage_id="logic_analysis",
            status="running",
            started_at=datetime.now(UTC),
        )

        raw_findings: list[RawFinding] = []
        try:
            logic_output = await self.logic_agent.analyze(
                report=context_report,
                scope=scope_str,
            )
            raw_findings = logic_output.findings
            logic_duration = int((time.monotonic() - t0) * 1000)
            logic_record.status = "completed"
            logic_record.completed_at = datetime.now(UTC)
            logic_record.duration_ms = logic_duration
            logic_record.stats = {
                "raw_findings_count": len(raw_findings),
                "notes": logic_output.analysis_notes[:200],
            }
            agent_records.append(logic_record)

            await self.ws_manager.broadcast({
                "type": "agent_completed",
                "run_id": run_id,
                "stage_id": "logic_analysis",
                "duration_ms": logic_duration,
                "stats": logic_record.stats,
            })
        except Exception as exc:
            logic_duration = int((time.monotonic() - t0) * 1000)
            logic_record.status = "failed"
            logic_record.completed_at = datetime.now(UTC)
            logic_record.duration_ms = logic_duration
            logic_record.error = str(exc)
            agent_records.append(logic_record)
            errors.append(f"Logic analysis failed: {exc}")

            await self.ws_manager.broadcast({
                "type": "agent_failed",
                "run_id": run_id,
                "stage_id": "logic_analysis",
                "error": str(exc),
            })
            return self._finalize_run(
                run_id=run_id,
                project_root=project_root,
                scope=scope_str,
                status="failed",
                started_at=started_at,
                start_time_monotonic=start_time_monotonic,
                agent_records=agent_records,
                findings=[],
                rejected_findings=[],
                errors=errors,
                provider_name=provider_name,
                model_name=model_name,
                items_retrieved=len(context_report.context_pack.related_context),
            )

        # -------------------------------------------------------------
        # Stage 3: Deterministic Line Verification
        # -------------------------------------------------------------
        line_verifier = LineVerifier(project_root)

        # -------------------------------------------------------------
        # Stage 4: Finding Reviewer Agent (LLM, independent)
        # -------------------------------------------------------------
        t0 = time.monotonic()
        await self.ws_manager.broadcast({
            "type": "agent_started",
            "run_id": run_id,
            "stage_id": "finding_reviewer",
            "agent_name": "Finding Reviewer Agent",
        })

        reviewer_agent = FindingReviewerAgent(
            provider=self.logic_agent.provider,
            project_root=project_root,
        )

        reviewer_record = AgentExecRecord(
            agent_id="finding_reviewer_agent_v1",
            stage_id="finding_reviewer",
            status="running",
            started_at=datetime.now(UTC),
        )

        for raw_f in raw_findings:
            # Deterministic line verification
            verified, actual_start, actual_end, note = line_verifier.verify_finding(raw_f)

            # Independent LLM review
            decision = await reviewer_agent.review_finding(raw_f)

            # Build canonical Finding
            final_title = decision.refined_title or raw_f.title
            final_desc = decision.refined_description or raw_f.description
            is_rejected = decision.verdict == "rejected" or not verified

            finding_obj = Finding(
                title=final_title,
                category=raw_f.category,
                severity=raw_f.severity,
                confidence=raw_f.confidence if verified else "Low",
                status="rejected" if is_rejected else "accepted",
                file_path=raw_f.file_path,
                line_start=actual_start,
                line_end=actual_end,
                line_verified=verified,
                affected_symbol=raw_f.affected_symbol,
                evidence=raw_f.evidence,
                description=final_desc,
                why_it_is_a_bug=raw_f.why_it_is_a_bug,
                expected_behavior=raw_f.expected_behavior,
                actual_behavior=raw_f.actual_behavior,
                related_files=raw_f.related_files,
                related_symbols=raw_f.related_symbols,
                suggested_fix_description=raw_f.suggested_fix_description,
                review_status=decision.verdict,
                reviewer_notes=f"{decision.notes} ({note})".strip(),
            )

            if is_rejected:
                rejected_findings.append(finding_obj)
                await self.ws_manager.broadcast({
                    "type": "finding_rejected",
                    "run_id": run_id,
                    "finding_id": finding_obj.finding_id,
                    "title": finding_obj.title,
                    "reason": finding_obj.reviewer_notes,
                })
            else:
                findings.append(finding_obj)
                await self.ws_manager.broadcast({
                    "type": "finding_accepted",
                    "run_id": run_id,
                    "finding_id": finding_obj.finding_id,
                    "title": finding_obj.title,
                    "severity": finding_obj.severity,
                    "confidence": finding_obj.confidence,
                    "file_path": finding_obj.file_path,
                    "line_start": finding_obj.line_start,
                })

        # Deduplicate accepted findings by (file_path, line_start, title)
        unique_findings: list[Finding] = []
        seen_keys: set[str] = set()
        for f in findings:
            key = f"{f.file_path}:{f.line_start}:{f.title.lower()}"
            if key not in seen_keys:
                seen_keys.add(key)
                unique_findings.append(f)
            else:
                rejected_findings.append(f)

        reviewer_duration = int((time.monotonic() - t0) * 1000)
        reviewer_record.status = "completed"
        reviewer_record.completed_at = datetime.now(UTC)
        reviewer_record.duration_ms = reviewer_duration
        reviewer_record.stats = {
            "accepted": len(unique_findings),
            "rejected": len(rejected_findings),
        }
        agent_records.append(reviewer_record)

        await self.ws_manager.broadcast({
            "type": "agent_completed",
            "run_id": run_id,
            "stage_id": "finding_reviewer",
            "duration_ms": reviewer_duration,
            "stats": reviewer_record.stats,
        })

        # -------------------------------------------------------------
        # Stage 5 (Phase 4): Deterministic Risk & Policy Post-Processing
        # -------------------------------------------------------------
        run_approval_summary: RunApprovalSummary | None = None
        if self.approval_service is not None:
            t_risk = time.monotonic()
            await self.ws_manager.broadcast({
                "type": "agent_started",
                "run_id": run_id,
                "stage_id": "risk_approval",
                "agent_name": "Risk & Policy Engine (Deterministic)",
            })
            risk_record = AgentExecRecord(
                agent_id="deterministic_risk_policy_v1",
                stage_id="risk_approval",
                status="running",
                started_at=datetime.now(UTC),
            )
            try:
                # Save run row first so foreign keys on risk_assessments/approval_decisions succeed
                pre_response = AnalysisRunResponse(
                    run_id=run_id,
                    project_root=str(project_root),
                    scope=scope_str,
                    status="running",
                    started_at=started_at,
                    summary=AnalysisSummary(
                        status="running",
                        provider=provider_name,
                        model=model_name,
                    ),
                    findings=unique_findings,
                    rejected_findings=rejected_findings,
                    agent_records=agent_records,
                    errors=errors,
                )
                self.db.save_analysis_run(pre_response)

                run_approval_summary = self.approval_service.evaluate_findings_for_run(
                    run_id=run_id,
                    findings=unique_findings,
                    artifact=context_report.artifact,
                )
                risk_dur = int((time.monotonic() - t_risk) * 1000)
                risk_record.status = "completed"
                risk_record.completed_at = datetime.now(UTC)
                risk_record.duration_ms = risk_dur
                risk_record.stats = {
                    "assessed": run_approval_summary.total_findings,
                    "blocked": run_approval_summary.blocked_count,
                    "pending": run_approval_summary.pending_decisions,
                }
                agent_records.append(risk_record)
                await self.ws_manager.broadcast({
                    "type": "risk_assessment_completed",
                    "run_id": run_id,
                    "stage_id": "risk_approval",
                    "duration_ms": risk_dur,
                    "summary": run_approval_summary.model_dump(),
                })
                await self.ws_manager.broadcast({
                    "type": "agent_completed",
                    "run_id": run_id,
                    "stage_id": "risk_approval",
                    "duration_ms": risk_dur,
                    "stats": risk_record.stats,
                })
            except Exception as exc:
                risk_dur = int((time.monotonic() - t_risk) * 1000)
                risk_record.status = "failed"
                risk_record.completed_at = datetime.now(UTC)
                risk_record.duration_ms = risk_dur
                risk_record.error = str(exc)
                agent_records.append(risk_record)
                errors.append(f"Risk/Policy post-processing failed: {exc}")
                await self.ws_manager.broadcast({
                    "type": "agent_failed",
                    "run_id": run_id,
                    "stage_id": "risk_approval",
                    "error": str(exc),
                })

        workflow_status = "completed"

        return self._finalize_run(
            run_id=run_id,
            project_root=project_root,
            scope=scope_str,
            status=workflow_status,
            started_at=started_at,
            start_time_monotonic=start_time_monotonic,
            agent_records=agent_records,
            findings=unique_findings,
            rejected_findings=rejected_findings,
            errors=errors,
            provider_name=provider_name,
            model_name=model_name,
            items_retrieved=len(context_report.context_pack.related_context),
            run_approval_summary=run_approval_summary,
        )

    def _finalize_run(
        self,
        run_id: str,
        project_root: Path,
        scope: str,
        status: WorkflowStatus,
        started_at: datetime,
        start_time_monotonic: float,
        agent_records: list[AgentExecRecord],
        findings: list[Finding],
        rejected_findings: list[Finding],
        errors: list[str],
        provider_name: str,
        model_name: str,
        items_retrieved: int,
        run_approval_summary: RunApprovalSummary | None = None,
    ) -> AnalysisRunResponse:
        completed_at = datetime.now(UTC)
        duration_ms = int((time.monotonic() - start_time_monotonic) * 1000)

        summary = AnalysisSummary(
            files_analyzed=1,
            functions_analyzed=len(findings) + len(rejected_findings),
            context_items_retrieved=items_retrieved,
            findings_detected=len(findings) + len(rejected_findings),
            findings_accepted=len(findings),
            findings_rejected=len(rejected_findings),
            duration_ms=duration_ms,
            status=status,
            provider=provider_name,
            model=model_name,
            prompt_version="logic_agent_v1",
            context_pack_version="2.0.0",
        )

        response = AnalysisRunResponse(
            run_id=run_id,
            project_root=str(project_root),
            scope=scope,
            status=status,
            started_at=started_at,
            completed_at=completed_at,
            summary=summary,
            findings=findings,
            rejected_findings=rejected_findings,
            agent_records=agent_records,
            errors=errors,
            run_approval_summary=run_approval_summary,
        )

        # Persist run to SQLite
        try:
            self.db.save_analysis_run(response)
        except Exception as exc:
            logger.error("Failed to persist analysis run to DB: %s", exc)

        # Broadcast completion
        asyncio.create_task(
            self.ws_manager.broadcast({
                "type": "analysis_completed" if status == "completed" else "analysis_failed",
                "run_id": run_id,
                "status": status,
                "findings_count": len(findings),
                "duration_ms": duration_ms,
            })
        )

        return response
