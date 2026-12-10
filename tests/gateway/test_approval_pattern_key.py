"""An approval prompt keeps its allowlist key on every hop from the gate to the viewer.

Observers (e.g. an orchestrator's risk gate) classify approvals by ``pattern_key``; a hop that
drops it makes a plugin-rule approval look like an ordinary one.
"""
import threading
from types import SimpleNamespace

from agent.managed_worker import WorkerControls
from gateway.session_managed_worker import _prompt_frame
from gateway.session_pending_controls import PendingControls

KEY = 'plugin_rule:awo_risk:messaging:mcp__awo__send'
DATA = {'request_id': 'r1', 'command': '<mcp__awo__send> (plugin approval rule)', 'description': 'risk gate',
        'pattern_key': KEY, 'pattern_keys': [KEY], 'allow_permanent': True, 'allow_session': True}


class _Events:
    def __init__(self):
        self.lock, self.published = threading.RLock(), []

    def publish(self, session_id, payload, event_type):
        self.published.append((event_type, payload))


def test_published_approval_prompt_carries_pattern_keys():
    events = _Events()
    PendingControls(events).register('s1', SimpleNamespace(), 7, dict(DATA))
    (event_type, prompt), = events.published
    assert event_type == 'approval.request'
    assert prompt['pattern_key'] == KEY and prompt['pattern_keys'] == [KEY]


def test_worker_forwards_pattern_keys_and_owner_accepts_them(monkeypatch):
    sent = []
    monkeypatch.setattr('tools.approval.ack_gateway_approval', lambda *a: True)
    worker = SimpleNamespace(channel=SimpleNamespace(send=lambda kind, **kw: sent.append((kind, kw))), route='k')
    WorkerControls.approval(worker, dict(DATA))
    (kind, frame), = sent
    assert frame['data']['pattern_key'] == KEY

    registered = []
    live = SimpleNamespace(controls=SimpleNamespace(remote_responders={}, pending={}), route='route')
    authority = SimpleNamespace(sessions={'s1': live},
                                register_approval=lambda sid, gen, route, data: registered.append(data))
    assert _prompt_frame(authority, SimpleNamespace(session_id='s1'), {'generation': 1},
                         SimpleNamespace(respond=None), {'type': kind, **frame})
    assert registered[0]['pattern_keys'] == [KEY]
