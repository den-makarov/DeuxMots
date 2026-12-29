# Regression tests

Follow the [root guide](../AGENTS.md). These conventions also apply to Go
tests beside the implementation.

- Use Node's test runner for modules, Python unittest for tools and Go
  testing for services. Name tests after observable behavior. Reproduce
  the failure, assert the intended result and check state after rejection.
- Use synthetic cards, temporary directories, loopback services and fake
  identities. Inject fetch or randomness where needed. Close servers and
  restore shared state even on assertion failure.
- For shared formats test a producer and a real consumer. Include an older
  release and a malformed fixture. Keep expected results independent of
  the implementation. Do not weaken checks to get a passing run.
