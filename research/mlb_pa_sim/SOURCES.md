# Data used by the MLB plate-appearance simulator

Read Dec 26 2026 from the SportsDataverse release files (repository licence CC BY 4.0; attribution: SportsDataverse,
`sportsdataverse-data`). Upstream is MLB Advanced Media: the Stats API and Baseball Savant / Statcast. MLBAM's own terms allow
**individual, non-commercial, non-bulk use** only, so this work is personal research; raw rows are never committed. If the
project is ever sold or offered as a paid service, this data needs MLBAM's permission first.

URL pattern: `https://github.com/sportsdataverse/sportsdataverse-data/releases/download/<tag>/<file>`

| tag | file | sha256 |
|---|---|---|
| mlb_officials | mlb_officials_2021.parquet | `3b9732f62f111bf3ba856aea893372b1f8039bca01f6364fd71ae8c939942bcc` |
| mlb_officials | mlb_officials_2022.parquet | `e833ee53472e23e43a7283a937d980685b0e6de2fe584baebc59389d48165662` |
| mlb_officials | mlb_officials_2023.parquet | `532f86f363d1e2529d87bb386381480d6d0cf51471662fca0010dd074ef41734` |
| mlb_officials | mlb_officials_2024.parquet | `3afde8ec82b77b14affc45e1c6fe18c35d4c065d3fc9880e100564bc276f127d` |
| mlb_officials | mlb_officials_2025.parquet | `473bc3b243b6572749b8efac3a61a16380785b1ad0f36595cd024084454be3ce` |
| mlb_officials | mlb_officials_2026.parquet | `afd4ba48d107cfe24755600c094d389458c8530646f95de6423fafceb2d8e36c` |
| mlb_pbp | mlb_pbp_2021.parquet | `58f584cd60370274108d65577b2570bb035e3a03469a31f17a65d017e091b861` |
| mlb_pbp | mlb_pbp_2022.parquet | `b2feb5ce8957cdf4c1d7812971c2c1bbb0cd2f627d4e7dd883e05ca0eeb24104` |
| mlb_pbp | mlb_pbp_2023.parquet | `73686122b0f5d8a5f5f4792ec5a4e09631906e63551deb0fd2967011e9ae901b` |
| mlb_pbp | mlb_pbp_2024.parquet | `5f7709022aa58091f5303e8b7ef67325906380aa1b0031e03975984d75a5dff6` |
| mlb_pbp | mlb_pbp_2025.parquet | `d179b5383bfd6cd4e8d8f510d8ddd286f2887c955ca795559cb130015a6021fb` |
| mlb_pbp | mlb_pbp_2026.parquet | `26c8f3aaf1786857894605ac074347c866bade5f45c02dc4e0ae1da1aa34df7c` |
| mlb_runners | mlb_runners_2021.parquet | `1de330b3693e3332b0de4c353b950894ffdf382cf649f16b4dc0f2ea2edf5286` |
| mlb_runners | mlb_runners_2022.parquet | `9a47787a2c885baee849138dc0720cf47e9bcf32b3f84b553efd4b0a337008fb` |
| mlb_runners | mlb_runners_2023.parquet | `e62472d7eead28e0d14583460b4153db0e54298d5b26f238152c25e5d9d80437` |
| mlb_runners | mlb_runners_2024.parquet | `cadcfc69274120fe6df97b933cef5b5ccd197656dca082fd8fd47ac03cff1cc4` |
| mlb_runners | mlb_runners_2025.parquet | `484d1293140fb1cd22f8b93f5137ae518bdf1624ffb6a62cd224fa820d52726c` |
| mlb_runners | mlb_runners_2026.parquet | `d5efe305445482713573cb69c9fd05381223a98ad8c5a9c166307af460492efa` |
| mlb_schedules | mlb_schedule_2021.parquet | `1f1af90752bad24f41cfcac2749770788b84ec8b0c83f8e53ac7d8dc8f8abc4e` |
| mlb_schedules | mlb_schedule_2022.parquet | `9143d2a1ecd9adfb38a06b2e6c4c899447007c53b20d6c32a6b3984fe11e1dfe` |
| mlb_schedules | mlb_schedule_2023.parquet | `55ebf47f043e549ba710d98513bd24641be2e0fb392dd3ce635cae526c0798b9` |
| mlb_schedules | mlb_schedule_2024.parquet | `36a7223becc12e7479d581e93508f1d72c7c77a3725765d56795aab77b2a2bfb` |
| mlb_schedules | mlb_schedule_2025.parquet | `aefe276246811557f128612f7d90f5d2f407d705efde289df41642fb39a7a1f1` |
| mlb_schedules | mlb_schedule_2026.parquet | `f6d583bd06155b6dadf604a483a9f0a6fa5e7aa1f0e2492143814af3f8a5ec47` |
| mlb_statcast | mlb_statcast_2021.parquet | `2a82bb0993f1177d2e0996515ec474bf014956e9ab493bc789ef89f451944ddc` |
| mlb_statcast | mlb_statcast_2022.parquet | `89c8b2763bae2d6f437ea392c7475ebe05601120941ec6aaff18ed24257d0de1` |
| mlb_statcast | mlb_statcast_2023.parquet | `51bc8118097dc634e7e0938c926901bc16c68d59707551fb2f4cd68cd5bdc3f1` |
| mlb_statcast | mlb_statcast_2024.parquet | `f21c4c50c329ce8445d743a50abd154280c70787b5c7b72ba6bbdfe2fdf14570` |
| mlb_statcast | mlb_statcast_2025.parquet | `cad455ac9f6a54cee56d3962ac06e6827f26862164113f147a1887b62f6f2d3c` |
| mlb_statcast | mlb_statcast_2026.parquet | `09e24c7df9303b3b38d32c216e53774b05fddcc107aa463f34a876909820ea9c` |

Not used: season-level Savant tables (season-end values, never known during the season). NO_DATA: weather, roof state,
injury lists, pregame lineup postings with times, and any DraftKings MLB game line.
