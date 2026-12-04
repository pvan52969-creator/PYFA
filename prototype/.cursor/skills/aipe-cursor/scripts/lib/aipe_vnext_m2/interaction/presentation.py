"""Central read-only presentation; diagnostics are preserved at every level."""
STAGES = (('REQUIREMENT', '正在梳理需求'), ('DISCOVERY', '正在明确项目目标'),
          ('REQUIREMENT_GAP', '正在梳理已有材料与缺口'), ('IMPLEMENTATION', '正在实现'),
          ('VALIDATION', '正在验证'), ('CORRECTIVE', '正在修正问题'),
          ('AUDIT', '正在独立核验'), ('WAITING_HUMAN', '等待你的决定'), ('BOOTSTRAP', '正在读取项目材料'))
ERRORS = (('VALIDATION_EXPECTATION_DEFECT', '验证规则本身存在问题，需要先修正验证定义。'),
          ('CODEX_ACTIVE_DECISION_CONTEXT_MISMATCH', '当前项目上下文已变化，需要重新读取最新状态后继续。'),
          ('E3_REQUEST_SUBJECT_CHANGED', '当前项目或候选已变化，需要重新读取后继续。'),
          ('UNRESOLVED_INTENT', '当前意图不明确，请选择本轮要做的事。'),
          ('INDEPENDENT_CONTEXT_REQUIRED', '需要交接到独立核验上下文。'),
          ('BOOTSTRAP_SOURCES_CHANGED_REDETECT', '项目材料已变化，需要重新识别项目状态。'))
NEXT = (('CONTINUE', '继续当前工作'), ('ASK_HUMAN', '请确认下一步'),
        ('RUN_VALIDATION', '验证当前实现'), ('RUN_CORRECTIVE', '修正当前问题'),
        ('RUN_INDEPENDENT_REVIEW', '交接独立核验'), ('STOP_BLOCKED', '先处理阻塞原因'))


def interaction_view(*, stage, goal, status, doing='', human_action_required=False, question=None,
                     result=None, blocked=False, reason='', owner=None, next_action='CONTINUE',
                     scope=None, impact=None, evidence_summary='', refs=(), candidate=None,
                     lineage=(), provenance=None, diagnostics=()):
    if next_action not in dict(NEXT):
        next_action = 'STOP_BLOCKED'
        blocked = True
    display = dict(STAGES).get(stage, stage if any('\u4e00' <= c <= '\u9fff' for c in stage) else '正在读取项目进度')
    common = {'status': status, 'blocked': blocked, 'execution_authorization': False,
              'next_action_code': next_action}
    level1 = {**common, 'stage': display, 'goal': goal, 'what_ai_is_doing': doing,
              'human_action_required': human_action_required, 'question': question, 'result': result,
              'next_action': dict(NEXT)[next_action]}
    level2 = {**common, 'why': dict(ERRORS).get(reason, '需要先处理当前阻塞项。' if blocked else reason),
              'blocker': reason if blocked else None, 'owner': owner, 'scope': scope,
              'decision_impact': impact, 'evidence_summary': evidence_summary}
    level3 = {**common, 'stage_code': stage, 'reason_code': reason, 'next_action_code': next_action,
              'refs': list(refs), 'candidate_identity': candidate, 'authority_lineage': list(lineage),
              'evidence_provenance': provenance, 'diagnostics': list(diagnostics)}
    return {'level1': level1, 'level2': level2, 'level3': level3}
