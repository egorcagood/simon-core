"""Opt-in connection-local STOP barrier, independent of provider/turn locks.

No device access or acoustic claims. Tokens never wrap and never survive a
connection. A cancelled provider thread retains its immutable old binding.
"""
from threading import RLock,local

class InterruptState:
    def __init__(self,enabled):
        if type(enabled) is not bool:raise ValueError('explicit_interrupt_optin_required')
        self.enabled=enabled;self.negotiated=False;self.current=0
        self.cancelled_through=0;self._pending=False
        self._lock=RLock();self._thread=local()

    @property
    def pending(self):
        with self._lock:return self._pending

    def negotiate(self):
        with self._lock:
            if not self.enabled or self.negotiated or self.current:raise ValueError('interrupt_negotiation_required')
            self.negotiated=True

    def begin(self,proposed=None):
        with self._lock:
            if not self.negotiated or self.pending or self.current>=2**31-1:raise ValueError('interrupt_barrier_closed')
            token=self.current+1 if proposed is None else proposed
            if type(token) is not int or not self.current<token<2**31:raise ValueError('invalid_turn_token')
            self.current=token;return token

    def bind(self,token):
        if type(token) is not int or not 0<token<2**31:raise ValueError('bounded_turn_token_required')
        self._thread.token=token

    def output(self,kind,payload):
        with self._lock:
            if not self.negotiated or kind not in (4,5,6,7):return kind,payload
            token=getattr(self._thread,'token',self.current)
            if not token:return kind,payload # pre-turn mute/status only
            if token!=self.current or token<=self.cancelled_through:return None
            return 24,token.to_bytes(4,'big')+bytes([kind])+payload

    def cancel(self,token):
        with self._lock:
            if type(token) is not int or not 0<token<=self.current:raise ValueError('invalid_cancel_token')
            if token<self.current:return False
            fresh=token>self.cancelled_through
            if fresh:self.cancelled_through=token;self._pending=True
            return fresh

    def complete_cancel(self,token,send):
        # A caller first joins the cancelled worker. Sending an ACK is not proof
        # of device silence: the player must separately reap its owned child.
        with self._lock:
            if token!=self.current or token!=self.cancelled_through or not self.pending:
                raise ValueError('stale_cancel_ack')
            if send(23,token.to_bytes(4,'big')) is not True:raise ValueError('cancel_ack_failed')
            self._pending=False
