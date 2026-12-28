# Code structure chart

Sources: `litebrowser/main.py` (read directly); layer rules and module roles from
`MODULE_REGISTRY.md` and `DEPENDENCY_GRAPH.md` (not re-checked against code).
Per-function links: run `python tools/code_map.py`, then read `CODE_MAP.md`.

## Layers

```mermaid
flowchart LR
  main[main.py] --> ui
  ui --> browser
  ui --> services
  ui --> core
  browser --> core
  services --> core
```

## Startup: main()

```mermaid
flowchart TD
  A[main] --> B[_sanitize_std_streams]
  B --> C[_saved_proxy_chromium_flag]
  C --> D[QApplication]
  D --> E[app_paths + log.configure]
  E --> F[_get_profile_dir]
  F --> G[profile_lock.try_acquire_process_lock]
  G --> H[recovery_service.begin_session / recover_startup]
  H --> I[VPN auto-connect, workspaces, bundled sites, cache cleanup]
  I --> J[AppShell x2: primary, secondary]
  J --> K[android_bridge_service.start_from_prefs]
  K --> L[app.exec_]
  L --> M[finish_application: stop bridge, end_session, persist_state, shutdown]
```
