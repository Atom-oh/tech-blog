"""Run the standby take-over steps from the command line (used by the Lambda path via SSM)."""
import sys
from pathlib import Path
from ctl import actions, controller as C
from ctl.events import emit
from ctl.watchdog import CFG, LOCK

if __name__ == "__main__":
    skip_failover = "--after-failover" in sys.argv
    cfg = {**CFG, "ACTOR": "lambda"}
    steps = actions.maz_steps(cfg)
    if skip_failover:
        steps = [s for s in steps if s[0] != "failover_done"]
    ran = C.run_once(LOCK, steps, lambda name: emit(name, actor="lambda"))
    Path("/etc/bench/watchdog.enabled").unlink(missing_ok=True)
    print("ran" if ran else "already-taken-over")
