---
description: Run the fast factory gates and quote the verdict line verbatim
---
Run `python3 tools/factory/gates.py fast`. Quote the final `FACTORY_GATES:` line verbatim.

- RED: show the tail of the failing step's log and your fix plan. Do not retry the same approach more than twice.
- MISCONFIGURED: name the missing tool or check. A check that could not run is never reported as passing.
