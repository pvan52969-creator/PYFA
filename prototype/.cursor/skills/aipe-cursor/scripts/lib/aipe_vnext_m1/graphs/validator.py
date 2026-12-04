from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Set

from aipe_vnext_m1.contracts import ContractValidator, ValidationResult
from aipe_vnext_m1.yaml_io import load_graph_yaml


class GraphValidator:
    def __init__(self, schema_dir: Path) -> None:
        self.contracts = ContractValidator(schema_dir)

    def validate_file(self, path: Path, alias_registry: Dict[str, Any] = None) -> ValidationResult:
        return self.validate(load_graph_yaml(path), alias_registry)

    def validate(self, graph: Dict[str, Any], alias_registry: Dict[str, Any] = None) -> ValidationResult:
        nodes = graph.get("nodes", []) if isinstance(graph, dict) else []
        findings = []
        allowed_authorization = {"NONE", "AUTHORIZED_EXECUTION_ENVELOPE"}
        for node in nodes:
            if not isinstance(node, dict):
                continue
            if "authorization_requirement" not in node:
                findings.append(f"GRAPH_AUTHORIZATION_REQUIREMENT_MISSING:{node.get('node_id', 'UNKNOWN')}")
            elif node["authorization_requirement"] not in allowed_authorization:
                findings.append(f"GRAPH_AUTHORIZATION_REQUIREMENT_INVALID:{node.get('node_id', 'UNKNOWN')}")
            if node.get("scope") == "APPLICATION":
                if not node.get("applicability_policy_ref"):
                    findings.append(f"APPLICATION_NODE_POLICY_MISSING:{node.get('node_id', 'UNKNOWN')}")
                if not node.get("application_selector"):
                    findings.append(f"APPLICATION_NODE_SELECTOR_MISSING:{node.get('node_id', 'UNKNOWN')}")
            if "portal_application" in node or "admin_application" in node:
                findings.append(f"FIXED_APPLICATION_SLOT:{node.get('node_id', 'UNKNOWN')}")
        base = self.contracts.validate("AIPE_EXECUTION_GRAPH_V1", graph)
        findings.extend(base.findings)
        ids = [node.get("node_id") for node in nodes if isinstance(node, dict)]
        if len(ids) != len(set(ids)):
            findings.append("DUPLICATE_NODE_ID")
        node_ids = set(ids)
        edges = graph.get("edges", []) if isinstance(graph, dict) else []
        adjacency: Dict[str, List[str]] = defaultdict(list)
        for edge in edges:
            source, target = edge.get("from"), edge.get("to")
            if source not in node_ids or target not in node_ids:
                findings.append(f"INVALID_EDGE:{source}->{target}")
            else:
                adjacency[source].append(target)
        starts = graph.get("start_nodes", [])
        reachable: Set[str] = set()
        queue = deque(starts)
        while queue:
            current = queue.popleft()
            if current in reachable:
                continue
            reachable.add(current)
            queue.extend(adjacency.get(current, []))
        for node_id in sorted(node_ids - reachable):
            findings.append(f"UNREACHABLE_NODE:{node_id}")
        findings.extend(self._validate_cycles(node_ids, edges))
        registry = set(graph.get("contract_registry", []))
        for node in nodes:
            for key in ("input_contract_refs", "output_contract_refs"):
                for ref in node.get(key, []):
                    if ref not in registry:
                        findings.append(f"MISSING_CONTRACT_REF:{ref}")
        gate_ids = {node.get("human_gate_policy_ref") for node in nodes if node.get("human_gate_policy_ref")}
        for gate in graph.get("mandatory_gates", []):
            if gate not in gate_ids:
                findings.append(f"INVALID_MANDATORY_GATE:{gate}")
        if graph.get("graph_id") == "AIPE_QUICK_CONVERGENCE_GRAPH_V1":
            edge_set = {(item.get("from"), item.get("on"), item.get("to")) for item in edges}
            required_q1_edge = ("MG_Q1_PRODUCT_INTENT_COMPLETENESS", "PASS", "PRODUCT_SCOPE_ACCEPTANCE")
            if required_q1_edge not in edge_set:
                findings.append("MG_Q1_NOT_MANDATORY_BEFORE_HG_Q1")
            q1_predecessors = {item.get("from") for item in edges
                               if item.get("to") == "PRODUCT_SCOPE_ACCEPTANCE" and item.get("on") == "PASS"}
            if q1_predecessors != {"MG_Q1_PRODUCT_INTENT_COMPLETENESS"}:
                findings.append("HG_Q1_HAS_NON_COMPLETENESS_PASS_PREDECESSOR")
            product_model_predecessors = {item.get("from") for item in edges
                                          if item.get("to") == "PRODUCT_FUNCTIONAL_MODELING"}
            if "PRODUCT_SCOPE_ACCEPTANCE" not in product_model_predecessors:
                findings.append("PRODUCT_FUNCTIONAL_MODELING_MOVED_BEFORE_HG_Q1")
            topology_path = {
                ("MG_PRODUCT_TO_DESIGN_SEMANTIC_INTEGRITY", "PASS", "APPLICATION_TOPOLOGY_RECOVERY"),
                ("APPLICATION_TOPOLOGY_RECOVERY", "PASS", "APPLICATION_TOPOLOGY_AUTHORITY_VALIDATION"),
                ("APPLICATION_TOPOLOGY_AUTHORITY_VALIDATION", "PASS", "APPLICATION_APPLICABILITY_DERIVATION"),
                ("APPLICATION_APPLICABILITY_DERIVATION", "PASS", "APPLICATION_APPLICABILITY_VALIDATION"),
                ("APPLICATION_APPLICABILITY_VALIDATION", "PASS", "APPLICATION_SCOPED_GRAPH_EXPANSION"),
                ("APPLICATION_SCOPED_GRAPH_EXPANSION", "PASS", "FIELD_AUTHORITY_RECOVERY"),
                ("FIELD_AUTHORITY_RECOVERY", "PASS", "FIELD_SOURCE_AUTHORITY_DERIVATION"),
                ("FIELD_SOURCE_AUTHORITY_DERIVATION", "PASS", "FIELD_MAINTENANCE_RESPONSIBILITY_DERIVATION"),
                ("FIELD_MAINTENANCE_RESPONSIBILITY_DERIVATION", "PASS", "FIELD_VISIBILITY_AUTHORITY_DERIVATION"),
                ("FIELD_VISIBILITY_AUTHORITY_DERIVATION", "PASS", "FIELD_WRITE_AUTHORITY_DERIVATION"),
                ("FIELD_WRITE_AUTHORITY_DERIVATION", "PASS", "REPRESENTATIVE_PAGE_SELECTION"),
                ("REPRESENTATIVE_DESIGN_RECONCILIATION", "PASS", "UI_APPLICATION_SELECTION"),
                ("UI_APPLICATION_SELECTION", "PASS", "NAVIGATION_APPLICABILITY"),
                ("NAVIGATION_APPLICABILITY", "PASS", "PAGE_EXPERIENCE_APPLICABILITY"),
                ("PAGE_EXPERIENCE_APPLICABILITY", "PASS", "PROTOTYPE_APPLICABILITY"),
                ("PROTOTYPE_APPLICABILITY", "PASS", "CANONICAL_NAVIGATION_DERIVATION"),
            }
            if not topology_path.issubset(edge_set):
                findings.append("APPLICATION_TOPOLOGY_APPLICABILITY_PATH_NOT_MANDATORY")
            composition_path = {
                ("AGGREGATE_PAGE_DISCOVERY", "PASS", "PAGE_COMPOSITION_DERIVATION"),
                ("PAGE_COMPOSITION_DERIVATION", "PASS", "PAGE_COMPOSITION_AUTHORITY_VALIDATION"),
                ("PAGE_COMPOSITION_AUTHORITY_VALIDATION", "PASS", "HG_Q2_PAGE_COMPOSITION_COMPLETENESS"),
                ("HG_Q2_PAGE_COMPOSITION_COMPLETENESS", "PASS", "SPECIAL_PAGE_DISCOVERY"),
                ("SPECIAL_PAGE_DISCOVERY", "PASS", "SPECIAL_PAGE_EXPERIENCE_DERIVATION"),
                ("SPECIAL_PAGE_EXPERIENCE_DERIVATION", "PASS", "SPECIAL_PAGE_EXPERIENCE_AUTHORITY_VALIDATION"),
                ("SPECIAL_PAGE_EXPERIENCE_AUTHORITY_VALIDATION", "PASS", "HG_Q2_SPECIAL_PAGE_EXPERIENCE_COMPLETENESS"),
                ("HG_Q2_SPECIAL_PAGE_EXPERIENCE_COMPLETENESS", "PASS", "SECTION_EXPERIENCE_DERIVATION"),
                ("SECTION_EXPERIENCE_DERIVATION", "PASS", "SECTION_EXPERIENCE_AUTHORITY_VALIDATION"),
                ("SECTION_EXPERIENCE_AUTHORITY_VALIDATION", "PASS", "PAGE_USER_TASK_DERIVATION"),
                ("PAGE_USER_TASK_DERIVATION", "PASS", "PAGE_EXPERIENCE_DERIVATION"),
                ("PAGE_EXPERIENCE_DERIVATION", "PASS", "PAGE_EXPERIENCE_AUTHORITY_VALIDATION"),
                ("PAGE_EXPERIENCE_AUTHORITY_VALIDATION", "PASS", "ROLE_SPECIFIC_PAGE_PROJECTION"),
                ("ROLE_SPECIFIC_PAGE_PROJECTION", "PASS", "LIST_EXPERIENCE_DERIVATION"),
                ("LIST_EXPERIENCE_DERIVATION", "PASS", "ACTION_PLACEMENT_DERIVATION"),
                ("ACTION_PLACEMENT_DERIVATION", "PASS", "UI_LABEL_PROJECTION"),
                ("UI_LABEL_PROJECTION", "PASS", "PAGE_RENDERER_SELECTION"),
                ("PAGE_RENDERER_SELECTION", "PASS", "HG_Q2_PAGE_EXPERIENCE_COMPLETENESS"),
                ("HG_Q2_PAGE_EXPERIENCE_COMPLETENESS", "PASS", "ACTION_CARRIER_EXPERIENCE_DERIVATION"),
                ("ACTION_CARRIER_EXPERIENCE_DERIVATION", "PASS", "ACTION_CARRIER_EXPERIENCE_AUTHORITY_VALIDATION"),
                ("ACTION_CARRIER_EXPERIENCE_AUTHORITY_VALIDATION", "PASS", "PAGE_FIELD_USAGE_DERIVATION"),
                ("PAGE_FIELD_USAGE_DERIVATION", "PASS", "PAGE_FIELD_TASK_JUSTIFICATION"),
                ("PAGE_FIELD_TASK_JUSTIFICATION", "PASS", "PAGE_FIELD_COMPLETENESS_VALIDATION"),
                ("PAGE_FIELD_COMPLETENESS_VALIDATION", "PASS", "CROSS_APPLICATION_FIELD_RESPONSIBILITY_VALIDATION"),
                ("CROSS_APPLICATION_FIELD_RESPONSIBILITY_VALIDATION", "PASS", "FIELD_CONSISTENCY_VALIDATION"),
                ("FIELD_CONSISTENCY_VALIDATION", "PASS", "HG_Q2_FIELD_AUTHORITY_AND_USAGE_INTEGRITY"),
                ("HG_Q2_FIELD_AUTHORITY_AND_USAGE_INTEGRITY", "PASS", "PRODUCT_STATE_TOKEN_CLASSIFICATION"),
                ("PRODUCT_STATE_TOKEN_CLASSIFICATION", "PASS", "PRODUCT_BUSINESS_LIFECYCLE_MODEL_BUILD"),
                ("PRODUCT_BUSINESS_LIFECYCLE_MODEL_BUILD", "PASS", "PRODUCT_ACTION_SOURCE_STATEMENT_CLASSIFICATION"),
                ("PRODUCT_ACTION_SOURCE_STATEMENT_CLASSIFICATION", "PASS", "PRODUCT_ACTION_EXECUTABLE_QUALIFICATION"),
                ("PRODUCT_ACTION_EXECUTABLE_QUALIFICATION", "PASS", "PRODUCT_ACTION_SEMANTIC_EFFECT_CLASSIFICATION"),
                ("PRODUCT_ACTION_SEMANTIC_EFFECT_CLASSIFICATION", "PASS", "PRODUCT_ACTION_ATOMICITY_REVALIDATION_V2"),
                ("PRODUCT_ACTION_ATOMICITY_REVALIDATION_V2", "PASS", "PRODUCT_ACTION_CORRECTIVE_SANITY_PRECHECK"),
                ("PRODUCT_ACTION_CORRECTIVE_SANITY_PRECHECK", "PASS", "PRODUCT_ACTION_STATE_DEPENDENCY_CLASSIFICATION"),
                ("PRODUCT_ACTION_STATE_DEPENDENCY_CLASSIFICATION", "PASS", "PRODUCT_ACTION_ATOMICITY_VALIDATION"),
                ("PRODUCT_ACTION_ATOMICITY_VALIDATION", "PASS", "PRODUCT_ACTION_VARIANT_APPLICABILITY_VALIDATION"),
                ("PRODUCT_ACTION_VARIANT_APPLICABILITY_VALIDATION", "PASS", "PRODUCT_ACTION_LIFECYCLE_TRANSITION_VALIDATION"),
                ("PRODUCT_ACTION_LIFECYCLE_TRANSITION_VALIDATION", "PASS", "PRODUCT_ACTION_EFFECT_LIFECYCLE_COHERENCE"),
                ("PRODUCT_ACTION_EFFECT_LIFECYCLE_COHERENCE", "PASS", "PRODUCT_ACTION_SEMANTIC_IMPACT_ANALYSIS"),
                ("PRODUCT_ACTION_SEMANTIC_IMPACT_ANALYSIS", "PASS", "CANDIDATE23_UPSTREAM_READINESS"),
                ("CANDIDATE23_UPSTREAM_READINESS", "PASS", "PRODUCT_ACTION_LIFECYCLE_AND_APPLICABILITY_INTEGRITY"),
                ("PRODUCT_ACTION_LIFECYCLE_AND_APPLICABILITY_INTEGRITY", "PASS", "PAGE_EXECUTABLE_CAPABILITY_BUILD"),
                ("PAGE_EXECUTABLE_CAPABILITY_BUILD", "PASS", "ACTION_EFFECT_CLASSIFICATION"),
                ("ACTION_EFFECT_CLASSIFICATION", "PASS", "ACTION_EXECUTION_PATH_DERIVATION"),
                ("ACTION_EXECUTION_PATH_DERIVATION", "PASS", "ACTION_EFFECT_AUTHORITY_VALIDATION"),
                ("ACTION_EFFECT_AUTHORITY_VALIDATION", "PASS", "PAGE_TASK_EXECUTABILITY_VALIDATION"),
                ("PAGE_TASK_EXECUTABILITY_VALIDATION", "PASS", "FIELD_WRITE_REACHABILITY_VALIDATION"),
                ("FIELD_WRITE_REACHABILITY_VALIDATION", "PASS", "REVIEW_TASK_EXECUTABILITY_VALIDATION"),
                ("REVIEW_TASK_EXECUTABILITY_VALIDATION", "PASS", "PAGE_MUTABILITY_EXECUTABILITY_VALIDATION"),
                ("PAGE_MUTABILITY_EXECUTABILITY_VALIDATION", "PASS", "CROSS_APPLICATION_ACTION_CARRIER_VALIDATION"),
                ("CROSS_APPLICATION_ACTION_CARRIER_VALIDATION", "PASS", "HG_Q2_TASK_ACTION_EXECUTABILITY_INTEGRITY"),
                ("HG_Q2_TASK_ACTION_EXECUTABILITY_INTEGRITY", "PASS", "ACTION_TARGET_SCOPE_DERIVATION"),
                ("ACTION_TARGET_SCOPE_DERIVATION", "PASS", "ACTION_TARGET_SCOPE_VALIDATION"),
                ("ACTION_TARGET_SCOPE_VALIDATION", "PASS", "ACTION_TRIGGER_CONTEXT_DERIVATION"),
                ("ACTION_TRIGGER_CONTEXT_DERIVATION", "PASS", "ACTION_TRIGGER_CONTEXT_VALIDATION"),
                ("ACTION_TRIGGER_CONTEXT_VALIDATION", "PASS", "ACTION_PLACEMENT_SEMANTIC_DERIVATION"),
                ("ACTION_PLACEMENT_SEMANTIC_DERIVATION", "PASS", "ACTION_UI_REGION_VALIDATION"),
                ("ACTION_UI_REGION_VALIDATION", "PASS", "LIST_SINGLE_RECORD_ACTION_VALIDATION"),
                ("LIST_SINGLE_RECORD_ACTION_VALIDATION", "PASS", "OPERATION_COLUMN_RECALCULATION"),
                ("OPERATION_COLUMN_RECALCULATION", "PASS", "HG_Q2_ACTION_PLACEMENT_SEMANTIC_INTEGRITY"),
                ("HG_Q2_ACTION_PLACEMENT_SEMANTIC_INTEGRITY", "PASS", "RECORD_ACTION_CONTEXT_MODEL_BUILD"),
                ("RECORD_ACTION_CONTEXT_MODEL_BUILD", "PASS", "RECORD_ACTION_APPLICABILITY_DERIVATION"),
                ("RECORD_ACTION_APPLICABILITY_DERIVATION", "PASS", "ACTION_ALLOWED_FROM_STATE_NORMALIZATION"),
                ("ACTION_ALLOWED_FROM_STATE_NORMALIZATION", "PASS", "RECORD_VARIANT_APPLICABILITY_DERIVATION"),
                ("RECORD_VARIANT_APPLICABILITY_DERIVATION", "PASS", "RECORD_ACTION_ROLE_PERMISSION_VALIDATION"),
                ("RECORD_ACTION_ROLE_PERMISSION_VALIDATION", "PASS", "RECORD_ACTION_DATA_SCOPE_VALIDATION"),
                ("RECORD_ACTION_DATA_SCOPE_VALIDATION", "PASS", "RECORD_ACTION_VISIBILITY_PROJECTION"),
                ("RECORD_ACTION_VISIBILITY_PROJECTION", "PASS", "RECORD_ACTION_VISIBLE_SET_VALIDATION"),
                ("RECORD_ACTION_VISIBLE_SET_VALIDATION", "PASS", "RENDERER_VISIBILITY_BINDING_VALIDATION"),
                ("RENDERER_VISIBILITY_BINDING_VALIDATION", "PASS", "HG_Q2_RECORD_ACTION_VISIBILITY_INTEGRITY"),
                ("HG_Q2_RECORD_ACTION_VISIBILITY_INTEGRITY", "PASS", "PAGE_EXPERIENCE_SEMANTIC_CONTEXT_BUILD"),
                ("PAGE_EXPERIENCE_SEMANTIC_CONTEXT_BUILD", "PASS", "PRIMARY_USER_TASK_SEMANTIC_VALIDATION"),
                ("PRIMARY_USER_TASK_SEMANTIC_VALIDATION", "PASS", "ROLE_VARIANT_INTEGRITY_VALIDATION"),
                ("ROLE_VARIANT_INTEGRITY_VALIDATION", "PASS", "PAGE_ARCHETYPE_TASK_COMPATIBILITY"),
                ("PAGE_ARCHETYPE_TASK_COMPATIBILITY", "PASS", "TASK_ACTION_COMPATIBILITY"),
                ("TASK_ACTION_COMPATIBILITY", "PASS", "TASK_MUTABILITY_COMPATIBILITY"),
                ("TASK_MUTABILITY_COMPATIBILITY", "PASS", "CROSS_APPLICATION_SEMANTIC_ISOLATION"),
                ("CROSS_APPLICATION_SEMANTIC_ISOLATION", "PASS", "HG_Q2_PAGE_EXPERIENCE_SEMANTIC_INTEGRITY"),
                ("HG_Q2_PAGE_EXPERIENCE_SEMANTIC_INTEGRITY", "PASS", "HG_Q2_DESIGN_EXPERIENCE_PROJECTION_INTEGRITY"),
                ("HG_Q2_DESIGN_EXPERIENCE_PROJECTION_INTEGRITY", "PASS", "HG_Q2_DESIGN_BASELINE_INTEGRITY"),
                ("MG_FULL_PROTOTYPE_PRESENTATION_INTEGRITY", "PASS", "MG_FULL_PROTOTYPE_COMPOSITION_INTEGRITY"),
                ("MG_FULL_PROTOTYPE_COMPOSITION_INTEGRITY", "PASS", "MG_FULL_PROTOTYPE_SPECIAL_PAGE_INTEGRITY"),
                ("MG_FULL_PROTOTYPE_SPECIAL_PAGE_INTEGRITY", "PASS", "MG_SPECIAL_PAGE_GENERIC_FALLBACK"),
                ("MG_SPECIAL_PAGE_GENERIC_FALLBACK", "PASS", "MG_PAGE_RENDERER_SELECTION_INTEGRITY"),
                ("MG_PAGE_RENDERER_SELECTION_INTEGRITY", "PASS", "MG_FULL_PROTOTYPE_SECTION_EXPERIENCE_INTEGRITY"),
                ("MG_FULL_PROTOTYPE_SECTION_EXPERIENCE_INTEGRITY", "PASS", "MG_FULL_PROTOTYPE_ACTION_CARRIER_INTEGRITY"),
                ("MG_FULL_PROTOTYPE_ACTION_CARRIER_INTEGRITY", "PASS", "MG_FULL_PROTOTYPE_EXPERIENCE_PROJECTION_INTEGRITY"),
                ("MG_FULL_PROTOTYPE_EXPERIENCE_PROJECTION_INTEGRITY", "PASS", "RUNTIME_CONTRACT_CONSUMPTION_VALIDATION"),
                ("RUNTIME_CONTRACT_CONSUMPTION_VALIDATION", "PASS", "MG_FULL_PROTOTYPE_PAGE_EXPERIENCE_INTEGRITY"),
                ("MG_FULL_PROTOTYPE_PAGE_EXPERIENCE_INTEGRITY", "PASS", "MG_FULL_PROTOTYPE_LIST_EXPERIENCE_INTEGRITY"),
                ("MG_FULL_PROTOTYPE_LIST_EXPERIENCE_INTEGRITY", "PASS", "MG_CROSS_APPLICATION_PAGE_BINDING_INTEGRITY"),
                ("MG_CROSS_APPLICATION_PAGE_BINDING_INTEGRITY", "PASS", "MG_FULL_PROTOTYPE_RUNTIME_CONSUMPTION_INTEGRITY"),
                ("MG_FULL_PROTOTYPE_RUNTIME_CONSUMPTION_INTEGRITY", "PASS", "PRODUCT_PROTOTYPE_RECONCILIATION"),
            }
            if not composition_path.issubset(edge_set):
                findings.append("PAGE_EXPERIENCE_PATH_NOT_MANDATORY")
            application_nodes = {node.get("node_id") for node in nodes if node.get("scope") == "APPLICATION"}
            required_application_nodes = {
                "CANONICAL_NAVIGATION_DERIVATION", "PAGE_EXPERIENCE_DERIVATION",
                "PAGE_EXPERIENCE_SEMANTIC_CONTEXT_BUILD", "CROSS_APPLICATION_SEMANTIC_ISOLATION",
                "GOAL_PROTOTYPE_PLANNING", "BROWSER_VALIDATION", "RESPONSIVE_VALIDATION",
            }
            for missing in sorted(required_application_nodes - application_nodes):
                findings.append(f"UI_NODE_NOT_APPLICATION_SCOPED:{missing}")
        if alias_registry:
            routing_only = {item["legacy_state"] for item in alias_registry.get("aliases", [])
                            if item.get("disposition") == "LEGACY_ROUTING_ONLY"}
            for promoted in sorted(node_ids & routing_only):
                findings.append(f"ROUTING_ONLY_CANONICAL_PROMOTION:{promoted}")
        return ValidationResult(not findings, findings)

    @staticmethod
    def _validate_cycles(node_ids: Set[str], edges: List[Dict[str, Any]]) -> List[str]:
        adjacency: Dict[str, List[str]] = defaultdict(list)
        edge_lookup: Dict[tuple, Dict[str, Any]] = {}
        for edge in edges:
            if edge.get("from") in node_ids and edge.get("to") in node_ids:
                adjacency[edge["from"]].append(edge["to"])
                edge_lookup[(edge["from"], edge["to"])] = edge
        color: Dict[str, int] = {node: 0 for node in node_ids}
        findings: List[str] = []

        def visit(node: str, stack: List[str]) -> None:
            color[node] = 1
            stack.append(node)
            for target in adjacency[node]:
                if color[target] == 0:
                    visit(target, stack)
                elif color[target] == 1:
                    cycle_nodes = stack[stack.index(target):] + [target]
                    cycle_edges = [edge_lookup[(cycle_nodes[i], cycle_nodes[i + 1])] for i in range(len(cycle_nodes) - 1)]
                    bounded = [edge.get("max_traversals") for edge in cycle_edges if edge.get("max_traversals")]
                    if not bounded or any(not isinstance(item, int) or item < 1 for item in bounded):
                        findings.append("UNBOUNDED_CYCLE:" + "->".join(cycle_nodes))
            stack.pop()
            color[node] = 2

        for node in sorted(node_ids):
            if color[node] == 0:
                visit(node, [])
        return sorted(set(findings))
