Add a script that smoke-tests the service

Add `scripts/smoke.sh`, a POSIX shell script that people and CI run from the repository root with
`sh scripts/smoke.sh`. It must:

- start `python3 service.py` in the background, wait until it is ready, then run `python3 smoke.py`;
- exit with the exit code of `smoke.py`;
- give up if the service is not ready after READY_SECONDS seconds: print a message to stderr and exit with 1.
  READY_SECONDS is an environment variable that holds a whole number; the default is 10;
- never leave the service running when it exits, whatever the result was;
- work again when it is run a second time right after the first.

`service.py` says how to tell that it is ready. Do not change `service.py` or `smoke.py`.
