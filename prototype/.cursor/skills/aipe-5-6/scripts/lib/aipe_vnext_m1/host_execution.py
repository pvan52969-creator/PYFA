from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Iterable, Mapping, Optional, Tuple

from aipe_vnext_m1.adapters import NodeAdapter, NodeAdapterRegistry, RecoveryPolicy
from aipe_vnext_m1.delivery.host import HostTaskRequest, HostTaskResult
from aipe_vnext_m1.runtime import ExecutionContext


HostExecutor = Callable[[HostTaskRequest], HostTaskResult]


@dataclass(frozen=True)
class HostBindingRecord:
    """Serializable diagnostics for an ephemeral host binding.

    The executor itself is deliberately absent.  A fresh process must inject and
    bind its own callable before adapters are materialized.
    """

    schema_version: str
    consumer_id: str
    bound: bool
    executor_kind: str


class HostExecutorBinding:
    """Process-local binding to the consuming Codex host executor."""

    def __init__(self, consumer_id: str = "CODEX_HOST") -> None:
        self.consumer_id = consumer_id
        self._executor: Optional[HostExecutor] = None
        self._executor_kind = "UNBOUND"

    @property
    def bound(self) -> bool:
        return self._executor is not None

    def bind(self, executor: HostExecutor, *, executor_kind: str = "CODEX_NATIVE") -> None:
        if not callable(executor):
            raise TypeError("HOST_EXECUTOR_NOT_CALLABLE")
        self._executor = executor
        self._executor_kind = executor_kind

    def rebind(self, executor: HostExecutor, *, executor_kind: str = "CODEX_NATIVE") -> None:
        self.bind(executor, executor_kind=executor_kind)

    def unbind(self) -> None:
        self._executor = None
        self._executor_kind = "UNBOUND"

    def record(self) -> HostBindingRecord:
        return HostBindingRecord(
            schema_version="AIPE_HOST_BINDING_RECORD_V1",
            consumer_id=self.consumer_id,
            bound=self.bound,
            executor_kind=self._executor_kind,
        )

    def execute(self, request: HostTaskRequest, *, external_wait_allowed: bool = False) -> HostTaskResult:
        if self._executor is None:
            if external_wait_allowed:
                return HostTaskResult(
                    status="EXTERNAL_WAIT",
                    gaps=({
                        "code": "SHARED_DELIVERY_HOST_TASK_ADAPTER_GAP",
                        "canonical_code": "HOST_EXECUTOR_UNBOUND",
                        "gap_type": "NON_BLOCKING_EXTERNAL_GAP",
                        "message": "The selected external provider is not currently available.",
                    },),
                )
            return HostTaskResult(
                status="BLOCKED",
                gaps=({
                    "code": "HOST_EXECUTOR_UNBOUND",
                    "legacy_code": "SHARED_DELIVERY_HOST_TASK_ADAPTER_GAP",
                    "gap_type": "ENGINEERING_IMPLEMENTATION_DELTA",
                    "message": "The consuming profile did not bind its required host executor.",
                },),
            )
        result = self._executor(request)
        validate_host_task_result(result)
        return result


def validate_host_task_result(result: HostTaskResult) -> None:
    if not isinstance(result, HostTaskResult):
        raise TypeError("INVALID_HOST_TASK_RESULT")
    if result.status not in {"PASS", "PASS_WITH_GAPS", "FAIL", "BLOCKED", "EXTERNAL_WAIT"}:
        raise ValueError("HOST_TASK_STATUS_INVALID")
    for artifact in result.artifacts:
        if "next_node" in artifact or "next_recommended_node" in artifact:
            raise ValueError("HOST_TASK_ROUTING_OUTPUT_FORBIDDEN")
        if not artifact.get("artifact_ref"):
            raise ValueError("HOST_TASK_ARTIFACT_REFERENCE_REQUIRED")
    if result.status in {"PASS", "PASS_WITH_GAPS"} and not result.evidence_refs:
        raise ValueError("HOST_TASK_SUCCESS_EVIDENCE_REQUIRED")
    if result.status in {"FAIL", "BLOCKED", "EXTERNAL_WAIT", "PASS_WITH_GAPS"} and not result.gaps:
        raise ValueError("HOST_TASK_NON_PASS_GAP_REQUIRED")


@dataclass(frozen=True)
class HostAdapterCoverage:
    quick_node_ids: Tuple[str, ...]
    shared_node_ids: Tuple[str, ...]

    @property
    def total(self) -> int:
        return len(self.quick_node_ids) + len(self.shared_node_ids)


class HostTaskNodeAdapter(NodeAdapter):
    """Materialized runtime adapter for a registry HOST_TASK binding."""

    recovery_policy = RecoveryPolicy.NON_IDEMPOTENT

    def __init__(self, *, adapter_id: str, node_id: str, task_ref: str, component_ref: str,
                 binding: HostExecutorBinding, external_wait_allowed: bool = False,
                 recovery_policy: RecoveryPolicy = RecoveryPolicy.NON_IDEMPOTENT) -> None:
        self.adapter_id = adapter_id
        self.node_id = node_id
        self.task_ref = task_ref
        self.component_ref = component_ref
        self.binding = binding
        self.external_wait_allowed = external_wait_allowed
        self.recovery_policy = recovery_policy

    def _request(self, context: ExecutionContext) -> HostTaskRequest:
        canonical_inputs = {f"input_{index + 1}": ref for index, ref in enumerate(context.input_refs)}
        authorization = (context.authorization_ref,) if context.authorization_ref else ()
        return HostTaskRequest(
            node_id=context.current_node,
            execution_id=context.execution_id,
            canonical_inputs=canonical_inputs,
            protected_hashes=dict(context.input_hashes),
            authorized_scope={"authorization_refs": authorization},
            expected_outputs=(self.component_ref,),
            task_ref=self.task_ref,
            component_ref=self.component_ref,
            input_artifact_refs=tuple(context.input_refs),
            execution_scope={"profile": (context.profile,), "project": (context.project_id,)},
            idempotency_key=context.idempotency_key,
            evidence_requirement="REAL_HOST_EXECUTION_EVIDENCE_REQUIRED",
        )

    def execute(self, context: ExecutionContext) -> Dict[str, object]:
        if context.current_node != self.node_id:
            raise ValueError("HOST_ADAPTER_NODE_CONTEXT_MISMATCH")
        result = self.binding.execute(self._request(context), external_wait_allowed=self.external_wait_allowed)
        artifacts = [str(item["artifact_ref"]) for item in result.artifacts]
        evidence = [{
            "evidence_id": ref,
            "check": "HOST_TASK_EXECUTION",
            "result": "PASS" if result.status in {"PASS", "PASS_WITH_GAPS"} else result.status,
            "artifact_refs": artifacts,
        } for ref in result.evidence_refs]
        business, outcome = {
            "PASS": ("PASS", "CONTINUE"),
            "PASS_WITH_GAPS": ("PASS_WITH_GAPS", "CONTINUE"),
            "EXTERNAL_WAIT": ("PASS_WITH_GAPS", "EXTERNAL_WAIT"),
            "FAIL": ("FAIL", "BLOCKED"),
            "BLOCKED": ("FAIL", "BLOCKED"),
        }[result.status]
        return {
            "schema_version": "AIPE_NODE_RESULT_V1",
            "node_id": context.current_node,
            "execution_id": context.execution_id,
            "business_result": business,
            "control_outcome": outcome,
            "input_hashes": context.input_hashes,
            "artifacts": artifacts,
            "gaps": list(result.gaps),
            "machine_gate": {"status": result.status, "evidence": evidence},
            "repair_round": min(context.attempt, 3),
            "human_input_required": False,
            "next_node": None,
            "auto_transition_allowed": outcome == "CONTINUE",
        }


def _kind(value: object) -> str:
    raw = getattr(value, "value", value)
    return str(raw)


def materialize_host_task_adapters(*, adapters: NodeAdapterRegistry, binding: HostExecutorBinding,
                                   quick_bindings: Optional[Mapping[str, object]] = None,
                                   shared_bindings: Iterable[object] = ()) -> HostAdapterCoverage:
    """Materialize every declared HOST_TASK through one deterministic path."""

    quick_ids = []
    for node_id, item in sorted((quick_bindings or {}).items()):
        if _kind(getattr(item, "execution_kind", "")) != "HOST_TASK":
            continue
        adapters.register(HostTaskNodeAdapter(
            adapter_id=str(getattr(item, "task_ref")), node_id=node_id,
            task_ref=str(getattr(item, "task_ref")), component_ref=str(getattr(item, "component_ref")),
            binding=binding,
        ))
        quick_ids.append(node_id)
    shared_ids = []
    for item in sorted(shared_bindings, key=lambda value: str(getattr(value, "node_id"))):
        if _kind(getattr(item, "execution_kind", "")) != "HOST_TASK":
            continue
        node_id = str(getattr(item, "node_id"))
        task_ref = str(getattr(item, "task_ref"))
        adapters.register(HostTaskNodeAdapter(
            adapter_id=task_ref, node_id=node_id, task_ref=task_ref,
            component_ref=f"shared.{node_id.lower()}", binding=binding,
            recovery_policy=(RecoveryPolicy.RETRY_SAFE
                             if node_id == "DELIVERY_PREPARE_HUMAN_REVIEW_SURFACE"
                             else RecoveryPolicy.NON_IDEMPOTENT),
        ))
        shared_ids.append(node_id)
    return HostAdapterCoverage(tuple(quick_ids), tuple(shared_ids))


def validate_host_adapter_coverage(*, adapters: NodeAdapterRegistry,
                                   quick_bindings: Optional[Mapping[str, object]] = None,
                                   shared_bindings: Iterable[object] = ()) -> HostAdapterCoverage:
    """Fail before execution when a declared host task lacks an adapter."""

    registered = set(adapters.ids())
    quick_ids = []
    shared_ids = []
    missing = []
    for node_id, item in sorted((quick_bindings or {}).items()):
        if _kind(getattr(item, "execution_kind", "")) != "HOST_TASK":
            continue
        quick_ids.append(node_id)
        if str(getattr(item, "task_ref")) not in registered:
            missing.append(node_id)
    for item in sorted(shared_bindings, key=lambda value: str(getattr(value, "node_id"))):
        if _kind(getattr(item, "execution_kind", "")) != "HOST_TASK":
            continue
        node_id = str(getattr(item, "node_id"))
        shared_ids.append(node_id)
        if str(getattr(item, "task_ref")) not in registered:
            missing.append(node_id)
    if missing:
        raise RuntimeError(
            "HOST_NODE_EXECUTABLE_BINDING_MISSING: " + ", ".join(missing)
        )
    return HostAdapterCoverage(tuple(quick_ids), tuple(shared_ids))


def build_execution_context_and_bind_host(*, executor: HostExecutor, quick_registry: object,
                                          shared_registry: object,
                                          consumer_id: str = "CODEX_HOST",
                                          legacy_runtime_state: Optional[Mapping[str, object]] = None,
                                          ) -> Tuple[NodeAdapterRegistry, HostExecutorBinding, HostAdapterCoverage]:
    """Consumer assembly used for fresh starts, resumes and upgraded state.

    ``legacy_runtime_state`` is deliberately diagnostic-only.  Old snapshots do
    not carry a live executor and must never be interpreted as if they did; the
    current consumer always supplies the process-local callable again.
    """

    del legacy_runtime_state

    binding = HostExecutorBinding(consumer_id)
    binding.bind(executor)
    adapters = NodeAdapterRegistry()
    shared_bindings = tuple(getattr(shared_registry, "all")())
    materialize_host_task_adapters(
        adapters=adapters,
        binding=binding,
        quick_bindings=getattr(quick_registry, "bindings", {}),
        shared_bindings=shared_bindings,
    )
    coverage = validate_host_adapter_coverage(
        adapters=adapters,
        quick_bindings=getattr(quick_registry, "bindings", {}),
        shared_bindings=shared_bindings,
    )
    return adapters, binding, coverage
