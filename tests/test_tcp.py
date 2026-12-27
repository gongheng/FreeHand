"""Deterministic TCP timing: no external DNS, sleep, or dependence on a platform's listen backlog."""
from __future__ import annotations

import errno
import socket
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from freehand.runtime import tcp, wsclient


@pytest.fixture
def network(monkeypatch, request):
    now = [0.0]
    sockets = [Mock() for _ in range(getattr(request, "param", 2))]
    for sock in sockets:
        sock.connect_ex.return_value = errno.EINPROGRESS
    targets = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 8001 + i)) for i in range(len(sockets))]
    selector = Mock()

    def select(timeout):
        now[0] += timeout
        return []

    selector.select.side_effect = select
    monkeypatch.setattr(tcp, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    fake = SimpleNamespace(socket=Mock(side_effect=sockets), SOCK_STREAM=socket.SOCK_STREAM,
                           timeout=socket.timeout, SOL_SOCKET=socket.SOL_SOCKET, SO_ERROR=socket.SO_ERROR,
                           getaddrinfo=lambda *a, **k: targets)
    monkeypatch.setattr(tcp, 'socket', fake)
    factory = MagicMock()
    factory.return_value.__enter__.return_value = selector
    monkeypatch.setattr(tcp, 'selectors', SimpleNamespace(DefaultSelector=factory, EVENT_WRITE=2))
    return now, sockets, selector


def test_ws_stalled_addresses_share_one_deadline(network):
    now, sockets, _ = network
    with pytest.raises(socket.timeout):
        wsclient._connect('localhost', 443, 'wss', 0.7)
    assert now[0] == pytest.approx(0.7)
    for sock in sockets:
        sock.connect_ex.assert_called_once()
        sock.close.assert_called_once()


@pytest.mark.parametrize('first, delay', [(errno.EINPROGRESS, 0.25), (errno.ECONNREFUSED, 0)])
def test_only_the_winner_is_returned_with_the_original_timeout(network, first, delay):
    now, (loser, winner), _ = network
    loser.connect_ex.return_value = first
    winner.connect_ex.return_value = 0
    track = Mock()
    assert wsclient._connect('localhost', 443, 'wss', 2, track) is winner
    assert now[0] == pytest.approx(delay)
    track.assert_called_once_with(winner)
    winner.settimeout.assert_called_once_with(2)
    winner.close.assert_not_called()
    loser.close.assert_called_once()


@pytest.mark.parametrize('network', [5], indirect=True)
@pytest.mark.parametrize('preferred', [socket.AF_INET6, socket.AF_INET])
@pytest.mark.parametrize('reachable', [False, True])
def test_alternate_family_gets_the_second_attempt_without_reordering_peers(network, monkeypatch, preferred, reachable):
    now, sockets, _ = network
    other = socket.AF_INET if preferred == socket.AF_INET6 else socket.AF_INET6
    families = [preferred, preferred, preferred, other, other]
    targets = []
    for index, family in enumerate(families):
        port = 8000 + index
        address = ('::1', port, 0, 0) if family == socket.AF_INET6 else ('127.0.0.1', port)
        targets.append((family, socket.SOCK_STREAM, 6, '', address))
    monkeypatch.setattr(tcp.socket, 'getaddrinfo', lambda *a, **kw: targets)
    attempts = []

    def connect(address):
        attempts.append((address, now[0]))
        return 0 if reachable and address == targets[3][-1] else errno.EINPROGRESS

    for sock in sockets:
        sock.connect_ex.side_effect = connect
    if reachable:
        assert tcp.connect_tcp(('localhost', 443), 2) is sockets[1]
        assert now[0] == pytest.approx(0.25)
        sockets[0].close.assert_called_once()
        sockets[1].close.assert_not_called()
        sockets[2].connect_ex.assert_not_called()
        return
    with pytest.raises(socket.timeout):
        tcp.connect_tcp(('localhost', 443), 2)
    assert [address for address, _ in attempts] == [targets[i][-1] for i in (0, 3, 1, 4, 2)]
    assert attempts[1][1] == pytest.approx(0.25)
    assert now[0] == pytest.approx(2)
    for sock in sockets:
        sock.close.assert_called_once()


def test_cancel_closes_pending_sockets(network):
    now, sockets, _ = network

    def cancel():
        if now[0] >= 0.3:
            raise InterruptedError('cancelled')

    with pytest.raises(InterruptedError):
        tcp.connect_tcp(('localhost', 443), 5, check_cancel=cancel)
    for sock in sockets:
        sock.close.assert_called_once()


@pytest.mark.parametrize('network', [3], indirect=True)
def test_short_deadline_still_reaches_a_third_address(network):
    now, (first, second, winner), _ = network
    winner.connect_ex.return_value = 0
    assert tcp.connect_tcp(('localhost', 443), 0.3) is winner
    assert 0 < now[0] < 0.3
    first.close.assert_called_once()
    second.close.assert_called_once()
    winner.close.assert_not_called()


def test_writable_socket_can_report_a_refusal(network):
    now, (first, winner), selector = network
    first.getsockopt.return_value = errno.ECONNREFUSED
    winner.getsockopt.return_value = 0
    selector.select.side_effect = [[(SimpleNamespace(fileobj=sock), 2)] for sock in (first, winner)]
    assert tcp.connect_tcp(('localhost', 443), 3) is winner
    assert now[0] == 0
    first.close.assert_called_once()
    winner.settimeout.assert_called_once_with(3)
    winner.close.assert_not_called()
