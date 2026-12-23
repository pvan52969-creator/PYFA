"""Explicit fixture migration under Human Decision M2 confirmation model 01."""
def confirm(test, session):
    test.assertEqual('HUMAN', session.progression['progression_control'])
    test.assertIsNotNone(getattr(session._formal_runtime, '_pending_control_request', None))
    test.log.user('确认')
    return session.interact()

def formal_handoff(test, session, adapter):
    before = session.candidate
    result = test.decide(session, adapter, '切 QUICK')
    test.assertEqual('PENDING_CONFIRMATION', result['status'])
    result = test.decide(session, adapter, '确认')
    test.assertEqual('CONTROL_CONFIRMED', result['status'])
    test.assertEqual(before, session.candidate)
