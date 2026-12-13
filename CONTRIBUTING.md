# Contributing

Use a Windows checkout and follow the setup in the README. Run the unit suite and stdio check before opening a pull request. Both work without the model. Include a regression test for behavior changes. For performance claims, include the GPU, window size, cache state and the boundaries of your timing.

Keep input serialized. Check focus before sending input, release held buttons on failures and never replay a partially executed gesture automatically. Keep changes to model startup in the WSL worker, separate from the upstream checkout.

Report issues with a minimal reproduction, Windows and WSL versions, Python versions and the affected tool. Redact window titles, full paths, prompts, captures and credentials. Use only a disposable demo window for interactive tests.
