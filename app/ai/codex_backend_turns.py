"""Turn completion and plan approval lifecycle for the Codex backend."""

from __future__ import annotations

from datetime import UTC, datetime
import json

from app.database import async_session
from app.errors import categorize_error_text
from app.events.bus import event_bus
from app.models.schedule import Schedule
from app.models.task import Task
from app.plan_states import PlanStatus
from app.task_states import TaskStatus
from app.turn_files import FILES_ROLE


class _CodexTurnMixin:
    """Interpret completed app-server turns in Vibe lifecycle terms."""

    async def _after_turn_completed(self, turn: dict):
        async with self._completion_lock:
            turn_id = str(turn.get('id', ''))
            for item in turn.get('items') or []:
                await self._handle_item(item, 'item/completed', turn_id)
            phase = self._turn_phases.get(turn_id, self._phase)
            status = turn.get('status', '')
            error = turn.get('error') or {}
            error_text = (
                error.get('message') if isinstance(error, dict) else str(error)
            )
            if status not in ('completed', 'succeeded'):
                if self._stopping or status == 'interrupted':
                    await self._finish_session()
                    return
                self._is_error_result = True
                self._last_result_event = error_text or f'Codex turn {status}'
                self._error_category = (
                    categorize_error_text(self._last_result_event)
                    or 'agent_turn_failed'
                )
                await self._finish_session()
                return

            pending_agents = self._collab_agents_pending_reason()
            if pending_agents:
                await self._emit_message(
                    'agent_event',
                    json.dumps({
                        'event': 'codex_subagents_pending',
                        'message': pending_agents,
                    }),
                )
                await self._start_turn(
                    pending_agents
                    + ' Use the collaboration wait operation now; do not '
                    'report a final result until every delegated agent has '
                    'reached a terminal state.',
                    phase=phase,
                )
                return

            if phase == 'plan':
                await self._complete_plan_turn(turn_id)
            else:
                await self._complete_execute_turn(turn_id)

    async def _complete_plan_turn(self, turn_id: str):
        plan_parts = self._turn_plans.get(turn_id) or self._turn_text.get(
            turn_id
        )
        plan_text = '\n\n'.join(part for part in (plan_parts or []) if part)
        if not plan_text:
            self._is_error_result = True
            self._last_result_event = 'Codex planning turn produced no plan'
            self._error_category = 'plan_not_delivered'
            await self._finish_session()
            return
        await self._save_design_plan(plan_text)
        self._plan_saved = True
        self.plan_saved_event.set()
        if self.auto_approve_plan:
            await self._continue_after_plan_approval()

    async def _continue_after_plan_approval(self):
        if await self._commit_plan_only_approval():
            return
        self._executing = True
        self._plan_approved = True
        self.plan_saved_event.clear()
        await self._start_turn(
            'The user approved the saved plan. Execute it now, complete all '
            'required verification and result gates, then report the result.',
            phase='execute',
        )

    async def _complete_execute_turn(self, turn_id: str):
        text = '\n\n'.join(
            part for part in self._turn_text.get(turn_id, []) if part
        )
        deliverable = (
            self._recorded_result if self._recorded_result is not None else text
        )
        files = list(self._recorded_files)
        self._result_text = deliverable
        self._last_result_event = deliverable
        self._agent_success = True
        if text or deliverable:
            await self._save_result(text or deliverable)
        await self._emit_message('result', deliverable)
        if files:
            await self._emit_message(
                FILES_ROLE, json.dumps({'files': files}, ensure_ascii=False)
            )
        await self._finish_session()

    async def _commit_plan_only_approval(self) -> bool:
        """Freeze a schedule-authoring plan and terminate without execution."""
        async with async_session() as db:
            task = await db.get(Task, self.task_id)
            if not task or not task.is_plan_only or not task.schedule_id:
                return False
            schedule = await db.get(Schedule, task.schedule_id)
            if not schedule:
                self._is_error_result = True
                self._last_result_event = 'Owning schedule was not found'
                self._error_category = 'plan_schedule_missing'
                await self._finish_session()
                return True
            now = datetime.now(UTC).isoformat()
            task.status = TaskStatus.COMPLETED
            task.completed_at = now
            task.updated_at = now
            schedule.plan = task.plan or ''
            schedule.plan_status = PlanStatus.READY.value
            schedule.plan_version = (schedule.plan_version or 0) + 1
            schedule.plan_error = None
            schedule.current_planning_task_id = None
            schedule.updated_at = now
            plan_version = schedule.plan_version
            schedule_id = schedule.id
            await db.commit()
        self._agent_success = True
        self._executing = False
        await event_bus.emit(
            'task_update',
            {'task_id': self.task_id, 'status': TaskStatus.COMPLETED},
        )
        await event_bus.emit(
            'schedule_plan_ready',
            {'schedule_id': schedule_id, 'plan_version': plan_version},
        )
        await self._finish_session()
        return True
