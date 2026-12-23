"""Limits and command freshness for the local simulator."""
import math

MAX_ALT=100.
LEASE=.25
RECOVERY={"LAND","RTL"}

def takeoff_alt(value):
    value=float(value)
    if not math.isfinite(value):
        raise ValueError("Invalid altitude")
    return min(MAX_ALT,max(3.,value))

class ControlPolicy:
    def __init__(self):
        self.history={}
        self.dropped=self.missing=0
        self.age_ms=None
        self.last_stamp=-1.
        self.last_rx=None

    def accept(self,msg,addr,now):
        # Both ends are on localhost and share a monotonic clock.
        try:
            stamp=float(msg["sent_s"])
            seq=msg["seq"]
        except (KeyError,TypeError,ValueError,OverflowError):
            return False
        if type(seq) is not int or seq<0 or not 0<=now-stamp<LEASE:
            return False
        old=self.history.get(addr)
        if stamp<=self.last_stamp or (old and seq<=old[0] and now-old[1]<2):
            return False
        if old and now-old[1]<2:
            self.missing+=max(0,seq-old[0]-1)
        if len(self.history)>=64:
            self.history.pop(next(iter(self.history)))
        self.history[addr]=(seq,now)
        self.last_stamp=stamp
        self.age_ms=(now-stamp)*1000
        return True
