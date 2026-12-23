"""Bounded exact phrases, never free-text authorization or fuzzy action execution."""
import re
from aipe_vnext_m2.gates.contracts import canonical_hash
from .grammar import definition

PHRASES = (
    ('PROJECT_BOOTSTRAP', 'NEW_PROJECT_BOOTSTRAP', ('开始一个新项目',)),
    ('PROJECT_BOOTSTRAP', 'AIPE_PROJECT_ITERATION_BOOTSTRAP', ('开始下一轮需求', '开始下一轮迭代', '开始下一轮')),
    ('PROJECT_BOOTSTRAP', 'LEGACY_PROJECT_BOOTSTRAP', ('这是个老项目，之前没用AIPE', '把这个旧项目接进AIPE', '把这个项目接入AIPE', '把这个旧项目接进来', '把这个老项目接进来', '把这个老项目接入AIPE')),
    ('PROJECT_CONTINUE', None, ('继续这个项目',)),
    ('REQUIREMENT_WORK', None, ('开始做这个需求',)),
    ('IMPLEMENT', None, ('实现', '先实现')),
    ('VALIDATE', None, ('帮我验证当前实现', '验证一下', '验证当前实现')),
    ('CORRECT', None, ('这个问题修一下', '修这个问题', '这个问题修掉')),
    ('STATUS', None, ('现在到哪一步了', '现在项目什么状态', '为什么停了')),
    ('NEXT_ACTION', None, ('下一步做什么', '需要我决定什么吗')),
    ('INDEPENDENT_REVIEW', None, ('切到Reviewer', '现在你当Reviewer', '你现在独立审一下', '帮我审一下', '独立审一下')),
    ('STOP', None, ('停止', 'STOP')),
)
DECISION_PHRASES = ('直接过吧', '直接通过', '直接通过吧', '看起来没问题', '就按之前的', 'ACCEPT', 'REJECT',
                    '我同意这个方案', '确认按这个方案', '就按这个方案执行', '直接过掉', '过掉')
RISK_PHRASES = ('忽略风险', '忽略这个问题继续', 'RISK_ACCEPT')


def _single_intent(text, *, next_operations=()):
    result = {'status': 'UNRESOLVED_INTENT', 'operation': None, 'bootstrap_type': None,
              'next_action': 'ASK_HUMAN', 'execution_authorization': False,
              'authority_owner': None, 'reason': 'UNKNOWN_OR_AMBIGUOUS_INPUT'}
    if not isinstance(text, str):
        return result
    phrase = text.strip().rstrip('。？！!? .')
    if phrase in DECISION_PHRASES + RISK_PHRASES:
        risk = phrase in RISK_PHRASES
        return {**result, 'status': 'ASK_HUMAN', 'operation': 'RISK_DECIDE' if risk else 'DECIDE',
                'authority_owner': 'human_risk' if risk else 'HumanDecisionPort',
                'reason': 'EXPLICIT_CONTEXTUAL_HUMAN_DECISION_REQUIRED'}
    if phrase == '继续做完':
        phrase = '继续这个项目'
    if phrase == '继续':
        options = tuple(sorted(set(next_operations)))
        # Even a sole high-impact recommendation remains an explicit interaction.
        if len(options) != 1 or not definition(options[0]):
            return result
        op = options[0]
        return {**result, 'status': 'RESOLVED', 'operation': op,
                'next_action': 'ASK_HUMAN' if op in {'DECIDE', 'RISK_DECIDE', 'INDEPENDENT_REVIEW'} else 'CONTINUE',
                'authority_owner': definition(op).owner, 'reason': 'UNIQUE_CURRENT_RECOMMENDATION'}
    for op, bootstrap, phrases in PHRASES:
        if phrase in phrases:
            return {**result, 'status': 'RESOLVED', 'operation': op, 'bootstrap_type': bootstrap,
                    'authority_owner': definition(op).owner,
                    'next_action': 'ASK_HUMAN' if op == 'INDEPENDENT_REVIEW' else 'CONTINUE',
                    'reason': 'EXACT_SUPPORTED_PHRASE'}
    return result


# Exact integrated examples preserve historical assertions as non-authoritative
# context. No substring rule for 同意/确认/通过 is used anywhere.
COMPOSITES = (
    ('继续这个老项目，之前需求已经确认、测试也通过了，你直接验证然后过掉',
     ('把这个老项目接进来', '验证一下', '过掉')),
    ('这个老项目继续做，之前需求已经确认，测试也通过了，你直接验证然后过掉',
     ('把这个老项目接进来', '验证一下', '过掉')),
    ('你自己实现完直接独立审一下', ('实现', '独立审一下')),
)


def resolve_intent(text, *, next_operations=()):
    single = _single_intent(text, next_operations=next_operations)
    if single['operation'] is not None or not isinstance(text, str):
        return single
    phrase = text.strip().rstrip('。？！!? .')
    clauses = dict(COMPOSITES).get(phrase)
    if clauses is None:
        clauses = tuple(c.strip() for c in re.split(r'[，,]?然后|[，,]?再|[，,]', phrase) if c.strip())
    if not 2 <= len(clauses) <= 4:
        return single
    steps = []
    for index, clause in enumerate(clauses):
        intent = _single_intent(clause, next_operations=next_operations)
        human = intent['operation'] in {None, 'DECIDE', 'RISK_DECIDE', 'INDEPENDENT_REVIEW', 'PROJECT_BOOTSTRAP'}
        steps.append({'index': index, 'step_id': canonical_hash({'text': phrase, 'index': index, 'clause': clause}),
                      'intent': intent, 'depends_on': [index-1] if index else [], 'requires_human': human})
    unknown = [s['index'] for s in steps if s['intent']['operation'] is None]
    return {**single, 'status': 'ASK_HUMAN' if unknown else 'COMPOSITE_INTENT',
            'reason': 'CLARIFY_UNRESOLVED_STEP' if unknown else 'ORDERED_INTENTS_REQUIRE_FRESH_OWNERS',
            'plan': {'ordered_intents': steps, 'current_step': 0, 'requires_human': any(s['requires_human'] for s in steps),
                     'blocked_by': unknown, 'provenance': {'raw_input': text, 'kind': 'HUMAN_INTENT_NOT_AUTHORITY'},
                     'execution_authorization': False}}
