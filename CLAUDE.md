# PyPSA GUI

Read `README.md`, above all *How it works* and *Develop*.

**The golden rule: the agent in the app can do whatever a user can do in the GUI.** A new control is done only when the agent can do the same. Mark it with `data-agent`, and test that the action really does it. Do not add an exception to `frontend/check-controls.mjs` to make the check pass.
