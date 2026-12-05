window.CAMPAIGN_CAPTURE = {
  "mode": "recorded_http",
  "initial": [
    {
      "accepted": 706,
      "conflicting": 0,
      "duplicate": 44,
      "invalid": 0,
      "outcome": "committed"
    },
    {
      "accepted": 705,
      "conflicting": 0,
      "duplicate": 45,
      "invalid": 0,
      "outcome": "committed"
    }
  ],
  "crash": {
    "stage": "after-log-sync",
    "client": "connection closed without a response",
    "exit_code": -9,
    "signal": "SIGKILL"
  },
  "recovery": {
    "event": "recovered",
    "recovery_us": 3476,
    "replayed": 693,
    "tail_repaired_bytes": 0,
    "wal_bytes": 93659
  },
  "retry": [
    {
      "accepted": 0,
      "conflicting": 0,
      "duplicate": 750,
      "invalid": 0,
      "outcome": "committed"
    },
    {
      "accepted": 697,
      "conflicting": 1,
      "duplicate": 53,
      "invalid": 1,
      "outcome": "committed"
    }
  ],
  "read_during_write": {
    "request": [
      "campaign-0",
      0,
      21600000
    ],
    "status": 200,
    "engine": {
      "clicks": 42,
      "conversions": 6,
      "ctr": 0.1640625,
      "impressions": 256
    },
    "duckdb_prior": {
      "impressions": 256,
      "clicks": 42,
      "conversions": 6,
      "ctr": 0.1640625
    }
  },
  "duplicate_only": {
    "accepted": 0,
    "conflicting": 0,
    "duplicate": 1,
    "invalid": 0,
    "outcome": "committed"
  },
  "other_crashes": [
    {
      "stage": "before-log-sync",
      "client": "connection closed without a response",
      "exit_code": -9,
      "signal": "SIGKILL"
    },
    {
      "stage": "duplicate-after-sync",
      "client": "connection closed without a response",
      "exit_code": -9,
      "signal": "SIGKILL"
    },
    {
      "stage": "checkpoint-before-rename",
      "client": "checkpoint scheduled by SIGUSR1",
      "exit_code": -9,
      "signal": "SIGKILL"
    },
    {
      "stage": "checkpoint-after-rename",
      "client": "checkpoint scheduled by SIGUSR1",
      "exit_code": -9,
      "signal": "SIGKILL"
    }
  ],
  "windows": [
    {
      "request": [
        "campaign-0",
        0,
        3600000
      ],
      "engine": {
        "clicks": 18,
        "conversions": 6,
        "ctr": 0.1836734693877551,
        "impressions": 98
      },
      "duckdb": {
        "impressions": 98,
        "clicks": 18,
        "conversions": 6,
        "ctr": 0.1836734693877551
      }
    },
    {
      "request": [
        "campaign-0",
        3600000,
        10800000
      ],
      "engine": {
        "clicks": 26,
        "conversions": 2,
        "ctr": 0.15294117647058825,
        "impressions": 170
      },
      "duckdb": {
        "impressions": 170,
        "clicks": 26,
        "conversions": 2,
        "ctr": 0.15294117647058825
      }
    },
    {
      "request": [
        "campaign-0",
        10800000,
        21600000
      ],
      "engine": {
        "clicks": 27,
        "conversions": 6,
        "ctr": 0.1232876712328767,
        "impressions": 219
      },
      "duckdb": {
        "impressions": 219,
        "clicks": 27,
        "conversions": 6,
        "ctr": 0.1232876712328767
      }
    },
    {
      "request": [
        "campaign-0",
        0,
        21600000
      ],
      "engine": {
        "clicks": 71,
        "conversions": 14,
        "ctr": 0.1457905544147844,
        "impressions": 487
      },
      "duckdb": {
        "impressions": 487,
        "clicks": 71,
        "conversions": 14,
        "ctr": 0.1457905544147844
      }
    },
    {
      "request": [
        "campaign-1",
        0,
        3600000
      ],
      "engine": {
        "clicks": 10,
        "conversions": 5,
        "ctr": 0.12658227848101267,
        "impressions": 79
      },
      "duckdb": {
        "impressions": 79,
        "clicks": 10,
        "conversions": 5,
        "ctr": 0.12658227848101267
      }
    },
    {
      "request": [
        "campaign-1",
        3600000,
        10800000
      ],
      "engine": {
        "clicks": 27,
        "conversions": 4,
        "ctr": 0.18243243243243243,
        "impressions": 148
      },
      "duckdb": {
        "impressions": 148,
        "clicks": 27,
        "conversions": 4,
        "ctr": 0.18243243243243243
      }
    },
    {
      "request": [
        "campaign-1",
        10800000,
        21600000
      ],
      "engine": {
        "clicks": 36,
        "conversions": 6,
        "ctr": 0.1572052401746725,
        "impressions": 229
      },
      "duckdb": {
        "impressions": 229,
        "clicks": 36,
        "conversions": 6,
        "ctr": 0.1572052401746725
      }
    },
    {
      "request": [
        "campaign-1",
        0,
        21600000
      ],
      "engine": {
        "clicks": 73,
        "conversions": 15,
        "ctr": 0.1600877192982456,
        "impressions": 456
      },
      "duckdb": {
        "impressions": 456,
        "clicks": 73,
        "conversions": 15,
        "ctr": 0.1600877192982456
      }
    },
    {
      "request": [
        "campaign-2",
        0,
        3600000
      ],
      "engine": {
        "clicks": 17,
        "conversions": 4,
        "ctr": 0.18085106382978725,
        "impressions": 94
      },
      "duckdb": {
        "impressions": 94,
        "clicks": 17,
        "conversions": 4,
        "ctr": 0.18085106382978725
      }
    },
    {
      "request": [
        "campaign-2",
        3600000,
        10800000
      ],
      "engine": {
        "clicks": 22,
        "conversions": 4,
        "ctr": 0.15172413793103448,
        "impressions": 145
      },
      "duckdb": {
        "impressions": 145,
        "clicks": 22,
        "conversions": 4,
        "ctr": 0.15172413793103448
      }
    },
    {
      "request": [
        "campaign-2",
        10800000,
        21600000
      ],
      "engine": {
        "clicks": 30,
        "conversions": 8,
        "ctr": 0.1282051282051282,
        "impressions": 234
      },
      "duckdb": {
        "impressions": 234,
        "clicks": 30,
        "conversions": 8,
        "ctr": 0.1282051282051282
      }
    },
    {
      "request": [
        "campaign-2",
        0,
        21600000
      ],
      "engine": {
        "clicks": 69,
        "conversions": 16,
        "ctr": 0.14587737843551796,
        "impressions": 473
      },
      "duckdb": {
        "impressions": 473,
        "clicks": 69,
        "conversions": 16,
        "ctr": 0.14587737843551796
      }
    },
    {
      "request": [
        "campaign-3",
        0,
        3600000
      ],
      "engine": {
        "clicks": 16,
        "conversions": 6,
        "ctr": 0.21333333333333335,
        "impressions": 75
      },
      "duckdb": {
        "impressions": 75,
        "clicks": 16,
        "conversions": 6,
        "ctr": 0.21333333333333335
      }
    },
    {
      "request": [
        "campaign-3",
        3600000,
        10800000
      ],
      "engine": {
        "clicks": 28,
        "conversions": 6,
        "ctr": 0.16568047337278108,
        "impressions": 169
      },
      "duckdb": {
        "impressions": 169,
        "clicks": 28,
        "conversions": 6,
        "ctr": 0.16568047337278108
      }
    },
    {
      "request": [
        "campaign-3",
        10800000,
        21600000
      ],
      "engine": {
        "clicks": 33,
        "conversions": 9,
        "ctr": 0.15207373271889402,
        "impressions": 217
      },
      "duckdb": {
        "impressions": 217,
        "clicks": 33,
        "conversions": 9,
        "ctr": 0.15207373271889402
      }
    },
    {
      "request": [
        "campaign-3",
        0,
        21600000
      ],
      "engine": {
        "clicks": 77,
        "conversions": 21,
        "ctr": 0.16702819956616052,
        "impressions": 461
      },
      "duckdb": {
        "impressions": 461,
        "clicks": 77,
        "conversions": 21,
        "ctr": 0.16702819956616052
      }
    },
    {
      "request": [
        "campaign-4",
        0,
        3600000
      ],
      "engine": {
        "clicks": 17,
        "conversions": 5,
        "ctr": 0.19318181818181818,
        "impressions": 88
      },
      "duckdb": {
        "impressions": 88,
        "clicks": 17,
        "conversions": 5,
        "ctr": 0.19318181818181818
      }
    },
    {
      "request": [
        "campaign-4",
        3600000,
        10800000
      ],
      "engine": {
        "clicks": 21,
        "conversions": 8,
        "ctr": 0.14,
        "impressions": 150
      },
      "duckdb": {
        "impressions": 150,
        "clicks": 21,
        "conversions": 8,
        "ctr": 0.14
      }
    },
    {
      "request": [
        "campaign-4",
        10800000,
        21600000
      ],
      "engine": {
        "clicks": 39,
        "conversions": 8,
        "ctr": 0.16738197424892703,
        "impressions": 233
      },
      "duckdb": {
        "impressions": 233,
        "clicks": 39,
        "conversions": 8,
        "ctr": 0.16738197424892703
      }
    },
    {
      "request": [
        "campaign-4",
        0,
        21600000
      ],
      "engine": {
        "clicks": 77,
        "conversions": 21,
        "ctr": 0.16348195329087048,
        "impressions": 471
      },
      "duckdb": {
        "impressions": 471,
        "clicks": 77,
        "conversions": 21,
        "ctr": 0.16348195329087048
      }
    },
    {
      "request": [
        "missing",
        0,
        60000
      ],
      "engine": {
        "clicks": 0,
        "conversions": 0,
        "ctr": null,
        "impressions": 0
      },
      "duckdb": {
        "impressions": 0,
        "clicks": 0,
        "conversions": 0,
        "ctr": null
      }
    }
  ],
  "benchmark": {
    "metadata": {
      "platform": "Linux-6.18.64-x86_64-with-glibc2.41",
      "cpus": 9,
      "cpu_model": "AMD EPYC 7763 64-Core Processor",
      "filesystem": "ext4 rw,nosuid,nodev,relatime",
      "seed": 1047,
      "events": 36000,
      "seed_events": 6000,
      "campaigns": 8,
      "minutes": 360,
      "duplicate_probability": 0.08,
      "late_probability": 0.12,
      "batch": 200,
      "queries": 600,
      "runs": 3,
      "loads": {
        "normal": {
          "write_workers": 3,
          "read_workers": 5,
          "pending": 4,
          "http_threads": 16
        },
        "overload": {
          "write_workers": 12,
          "read_workers": 5,
          "pending": 2,
          "http_threads": 24
        }
      },
      "build": "GCC 14.2.0, C++20 Release (-O3 -DNDEBUG), cpp-httplib 0.68.0",
      "timing": "Loopback HTTP with a new connection per request. Workloads use one WAL sync per admitted batch."
    },
    "median": {
      "serial-normal": {
        "http_error_rate": 0.0,
        "accepted_events": 27645,
        "accepted_events_per_second": 42407.165196853544,
        "peak_rss_kib": 10320,
        "wal_total_bytes": 1515549,
        "wal_growth_bytes": 1267994,
        "launch_ms": 9.755233,
        "restart_ready_ms": 26.102052,
        "verified_windows": 30,
        "sync_us": 372969,
        "query_lock_wait_us": 1817579,
        "query": {
          "p50_ms": 4.90211,
          "p95_ms": 12.918739,
          "p99_ms": 21.504779
        },
        "successful_write": {
          "p50_ms": 9.212354,
          "p95_ms": 20.654866,
          "p99_ms": 25.92229
        },
        "write_status": {
          "200": 150
        },
        "read_status": {
          "200": 600
        }
      },
      "concurrent-normal": {
        "http_error_rate": 0.0,
        "accepted_events": 27645,
        "accepted_events_per_second": 50347.74419267864,
        "peak_rss_kib": 10384,
        "wal_total_bytes": 1515549,
        "wal_growth_bytes": 1267994,
        "launch_ms": 11.178442,
        "restart_ready_ms": 30.485245,
        "verified_windows": 30,
        "sync_us": 426401,
        "query_lock_wait_us": 8653,
        "query": {
          "p50_ms": 2.389305,
          "p95_ms": 5.422863,
          "p99_ms": 10.428459
        },
        "successful_write": {
          "p50_ms": 8.537353,
          "p95_ms": 17.592104,
          "p99_ms": 21.11904
        },
        "write_status": {
          "200": 150
        },
        "read_status": {
          "200": 600
        }
      },
      "concurrent-overload": {
        "http_error_rate": 0.14933333333333335,
        "accepted_events": 7291,
        "accepted_events_per_second": 23749.19085080061,
        "peak_rss_kib": 9536,
        "wal_total_bytes": 581730,
        "wal_growth_bytes": 334175,
        "launch_ms": 9.854754,
        "restart_ready_ms": 15.161344,
        "verified_windows": 30,
        "sync_us": 98739,
        "query_lock_wait_us": 2995,
        "query": {
          "p50_ms": 1.666427,
          "p95_ms": 8.166815,
          "p99_ms": 13.038075
        },
        "successful_write": {
          "p50_ms": 13.12231,
          "p95_ms": 20.178046,
          "p99_ms": 22.952555
        },
        "write_status": {
          "200": 38,
          "429": 112
        },
        "read_status": {
          "200": 600
        }
      }
    }
  },
  "reproduce": "./scripts/verify-release.sh"
};
