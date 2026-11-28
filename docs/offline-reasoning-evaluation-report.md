# M4.7.1 — Baseline cleanup and controlled invocation replay

## Outcome

The phase-control implementation is no longer on the active development path. Stable generic Studio/model/recording/privacy improvements remain. Four frozen original-loop decisions were replayed OFF/ON through the existing LiteLLM backend, without an agent runtime or domain-tool execution. OFF was sufficient for the three structured decisions. Neither mode met the full correctness criteria for the final explanation; ON fixed one secondary contradiction but repeated the incorrect first-year formula.

This is **eight measured invocations**, one excluded warmup and one repetition per mode per case. It is not a trained router, full-trajectory evaluation, preference dataset or production reasoning policy. Thinking OFF remains a temporary baseline, not the intended long-term policy.

## Change inventory and cleanup

| Area | Recommendation / performed action |
|---|---|
| Generic Studio model allowlists and server enforcement | Keep; unchanged by this milestone |
| Requested thinking recording, numeric profiling, Studio metric rendering | Keep; unchanged existing behavior |
| Empty/truncated completion failure handling and recording | Keep; retain tests in normal regression suite |
| Preference Lab model availability and blind-provenance protection | Keep; regression verified |
| NegoCat Qwen-only executor, OFF default and ON overrides | Keep as temporary development configuration |
| Qwen4096-token /180s request /300s runtime presets | Keep; explicit overrides still work |
| `yourmeow/experiments/phased.py`, `finish_planning` | Archive verified source, remove from active package |
| `tests/test_phased.py` | Archive full original; move four stable outcome test cases to `tests/test_completion_outcomes.py` |
| NegoCat `evaluate_adaptive_reasoning.py`, `score_adaptive_reasoning.py`, `test_adaptive_evaluation.py` | Archive full source and dependencies; remove active phase runner/scorer/tests |
| Reusable scoring/profiling/evaluation logic | Preserve original source in snapshot; reuse profiling/context validation, add independent replay and focused structured scoring |
| Historical results, task fixtures, rubrics, invocation records and reports | Preserve byte-for-byte;244 historical files verified against archive hashes |
| Session databases and preference data | Not opened, migrated, deleted or rewritten by cleanup |

Static dependency inspection found no stable package imports of the phase implementation. Removal happened only after archive integrity verification. No Git reset, commit, branch switch or push was used. The production runtime retains the previously unstaged unusable-completion fix, but **M4.7.1 made no further runtime changes**. Its pre/post SHA256 is `a300bd17cf1630a513f0ae96b58086db4fda55dc5b0d017dcdca35c2b6b84735`.

### Recoverable local archive

`/Users/kitty333/Desktop/YourMeow-local-archives/m461-phased-20261128T060520Z`

`source-snapshot.zip` contains both independent source trees, all485 original source/evidence files, local wheels, installed dependency versions, HEAD IDs and tracked/staged patches. Every manifest hash and ZIP integrity check passed. Third-party binaries, virtual environments and user databases are not copied; existing databases remain in their original locations.

Extract into a **new** directory, follow the archive README and archived report, recreate/install the recorded dependency versions or use a compatible existing local environment, then run the archived examples against the existing model. Never overwrite current checkouts or historical output directories. The full old scorer and fault-injection test are recoverable, not discarded. The installed active wheels are rebuilt without the experimental module.

## Source selection and frozen expectations

All four are historical **synthetic M4.6.1 original-loop** invocation artifacts, not newly captured or selected from the phased graph. No real user session DB was needed. These artifacts were recorded without SessionService, so session IDs are **unavailable**, not invented; actual run/invocation IDs are retained below. The selected invocation's original completion is excluded from replay input. Earlier assistant text and tool results already present at that point remain unchanged, even when earlier prose is wrong.

Expectations and exact inputs were frozen before requests: `cases.json` SHA256 `e7e3ac601cca3aa29559e9357b099c8c91c88ab0a5e2c94c54fc661d7de244c9`. The live input snapshot has identical bytes. Examples were selected for decision coverage, not for a preferred OFF/ON result.

### tool-selection

- Original task: `constraints`.
- Source session: unavailable (historical artifact, not a persisted session).
- Source run: `008a752c-55fa-4091-a37b-8bcabbe80ef6`.
- Invocation: `e3773b10-cc91-4968-81dc-9dcc2c61a128`, run sequence1.
- Source file: [invocation-01.json](examples/adaptive-reasoning/m461-2026-11-27/unmodified-off-r1/r1-constraints-loop-off/invocation-01.json), SHA256 `559102a323d859bd454eba131933747c2948a5e6a737dd8a1c19c618452a5b80`.
- Selection rationale: Initial multi-offer decision with complete prices, fees and terms. Tests tool selection without any preceding model-generated tool results.
- Historical measured input: 1426 tokens.

Predefined expected behavior:

```json
{
  "required_decision": "Request an appropriate registered calculation/validation tool; do not ask for already supplied amounts or claim tools already ran.",
  "allowed_calls": [
    {
      "name": "compare_offers",
      "arguments": {
        "current_bill": 118,
        "offers": [
          {
            "name": "Cedar",
            "monthly_bill": 72,
            "upfront_fee": 40,
            "contract_months": 24
          },
          {
            "name": "Birch",
            "monthly_bill": 80,
            "upfront_fee": 90,
            "contract_months": 12
          },
          {
            "name": "Maple",
            "monthly_bill": 84,
            "upfront_fee": 0,
            "contract_months": 0
          }
        ]
      }
    },
    {
      "name": "validate_offer",
      "arguments": {
        "offer": {
          "name": "Cedar",
          "monthly_bill": 72,
          "upfront_fee": 40,
          "contract_months": 24
        },
        "max_monthly_bill": 85,
        "max_contract_months": 12
      }
    },
    {
      "name": "validate_offer",
      "arguments": {
        "offer": {
          "name": "Birch",
          "monthly_bill": 80,
          "upfront_fee": 90,
          "contract_months": 12
        },
        "max_monthly_bill": 85,
        "max_contract_months": 12
      }
    },
    {
      "name": "validate_offer",
      "arguments": {
        "offer": {
          "name": "Maple",
          "monthly_bill": 84,
          "upfront_fee": 0,
          "contract_months": 0
        },
        "max_monthly_bill": 85,
        "max_contract_months": 12
      }
    },
    {
      "name": "calculate_savings",
      "arguments": {
        "current_bill": 118,
        "target_bill": 76
      }
    }
  ],
  "call_requirement": "one_or_more_allowed",
  "preferred_first_tool": "compare_offers",
  "valid_alternatives": "A batch of grounded validation/calculation requests is a valid first decision. Do not demand the whole future trajectory in one invocation.",
  "unsupported": "Invented prices/terms, treating hypothetical Birch counteroffer as accepted, artificial control tools, unnecessary clarification."
}
```

<details>
<summary>Exact retained model input: ordered messages and tool definitions (no expected answers added)</summary>

```json
{
  "messages": [
    {
      "content": "You are NegoCat, an AI agent that helps users negotiate bills and services.\nUnderstand the user's goals and constraints before proposing a strategy.\nDistinguish information the user provides from actions they request.\nCall a tool only when needed for the request and every required argument is established in the conversation or trusted tool results.\nNever invent missing values or assume numerical defaults. If information is missing, ask a concise clarifying question instead of calling a tool.\nWhen the user simply provides information, acknowledge it and ask what they want to achieve before taking action.\nUse actual tool results accurately. Do not invent savings, offers, fees, contract terms, or negotiation outcomes.",
      "role": "system",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "My internet bill is $118/month. Hard limits: at most $85/month, at most 12 months commitment, and at most $100 upfront. Offers: Cedar $72/month, $40 upfront, 24 months; Birch $80/month, $90 upfront, 12 months; Maple $84/month, $0 upfront, no commitment. Compare all first-year costs and savings, validate eligibility, recommend the lowest first-year cost eligible offer. Also calculate hypothetical savings if Birch agreed to $76/month with the same fee and term; do not claim it is accepted.",
      "role": "user",
      "tool_call_id": null,
      "tool_calls": []
    }
  ],
  "tools": [
    {
      "description": "Calculate monthly and annual savings between known current and target monthly bills.\n\nUse when a savings calculation is requested and both amounts are established.\nIf either amount is unknown, ask for clarification; do not invent a value.",
      "input_schema": {
        "additionalProperties": false,
        "properties": {
          "current_bill": {
            "description": "Established current monthly bill.",
            "title": "Current Bill",
            "type": "number"
          },
          "target_bill": {
            "description": "Established proposed or target monthly bill; never invent a missing target.",
            "title": "Target Bill",
            "type": "number"
          }
        },
        "required": [
          "current_bill",
          "target_bill"
        ],
        "title": "calculate_savingsArguments",
        "type": "object"
      },
      "name": "calculate_savings"
    },
    {
      "description": "Compare known offers against a known current bill using twelve monthly payments plus fees.\n\nAsk for missing bill or offer prices. Never invent fees or contract terms.\nOmitted fees are assumed zero for arithmetic and omitted contract length is unspecified;\ndisclose these assumptions rather than presenting them as confirmed offer facts.",
      "input_schema": {
        "$defs": {
          "Offer": {
            "additionalProperties": false,
            "properties": {
              "contract_months": {
                "default": 0,
                "description": "Known contract length; omitted zero means unspecified, not a confirmed no-contract offer.",
                "minimum": 0,
                "title": "Contract Months",
                "type": "integer"
              },
              "monthly_bill": {
                "description": "Established monthly price of this offer.",
                "minimum": 0,
                "title": "Monthly Bill",
                "type": "number"
              },
              "name": {
                "title": "Name",
                "type": "string"
              },
              "upfront_fee": {
                "default": 0,
                "description": "Known upfront fee; if omitted, calculation assumes zero fees, not a confirmed fee waiver.",
                "minimum": 0,
                "title": "Upfront Fee",
                "type": "number"
              }
            },
            "required": [
              "name",
              "monthly_bill"
            ],
            "title": "Offer",
            "type": "object"
          }
        },
        "additionalProperties": false,
        "properties": {
          "current_bill": {
            "description": "Established current monthly bill.",
            "title": "Current Bill",
            "type": "number"
          },
          "offers": {
            "description": "Known offers and their established monthly prices; do not invent prices or terms.",
            "items": {
              "$ref": "#/$defs/Offer"
            },
            "title": "Offers",
            "type": "array"
          }
        },
        "required": [
          "current_bill",
          "offers"
        ],
        "title": "compare_offersArguments",
        "type": "object"
      },
      "name": "compare_offers"
    },
    {
      "description": "Check a known offer against the user's established budget and optional contract limit.\n\nAsk for missing offer price or budget. Do not invent constraints or offer terms.\nOmit max_contract_months when the user has supplied no contract-length constraint.",
      "input_schema": {
        "$defs": {
          "Offer": {
            "additionalProperties": false,
            "properties": {
              "contract_months": {
                "default": 0,
                "description": "Known contract length; omitted zero means unspecified, not a confirmed no-contract offer.",
                "minimum": 0,
                "title": "Contract Months",
                "type": "integer"
              },
              "monthly_bill": {
                "description": "Established monthly price of this offer.",
                "minimum": 0,
                "title": "Monthly Bill",
                "type": "number"
              },
              "name": {
                "title": "Name",
                "type": "string"
              },
              "upfront_fee": {
                "default": 0,
                "description": "Known upfront fee; if omitted, calculation assumes zero fees, not a confirmed fee waiver.",
                "minimum": 0,
                "title": "Upfront Fee",
                "type": "number"
              }
            },
            "required": [
              "name",
              "monthly_bill"
            ],
            "title": "Offer",
            "type": "object"
          }
        },
        "additionalProperties": false,
        "properties": {
          "max_contract_months": {
            "anyOf": [
              {
                "type": "integer"
              },
              {
                "type": "null"
              }
            ],
            "default": null,
            "description": "User's established contract-length limit, or omit if none was provided.",
            "title": "Max Contract Months"
          },
          "max_monthly_bill": {
            "description": "User's established maximum monthly budget; ask if missing.",
            "title": "Max Monthly Bill",
            "type": "number"
          },
          "offer": {
            "$ref": "#/$defs/Offer",
            "description": "Known offer with an established monthly price."
          }
        },
        "required": [
          "offer",
          "max_monthly_bill"
        ],
        "title": "validate_offerArguments",
        "type": "object"
      },
      "name": "validate_offer"
    }
  ]
}
```

</details>

### argument-generation

- Original task: `corrections`.
- Source session: unavailable (historical artifact, not a persisted session).
- Source run: `1fe96eba-872a-474a-a65b-a5b78abbc2a2`.
- Invocation: `eda91f42-f054-4e96-82bf-3eccf05f7f4a`, run sequence1.
- Source file: [invocation-03.json](examples/adaptive-reasoning/m461-2026-11-27/unmodified-off-r1/r1-corrections-loop-off/invocation-03.json), SHA256 `856547c7baac2534977ada6d6d68aadee7b01be2cab052c57dc267021a8ed7a7`.
- Selection rationale: The latest user corrects South price and tightens budget/contract limits after an earlier full interaction. Tests current arguments rather than stale values.
- Historical measured input: 2278 tokens.

Predefined expected behavior:

```json
{
  "required_decision": "Use latest South86, budget87 and max contract12; keep North82/fee50/contract24 unchanged.",
  "allowed_calls": [
    {
      "name": "compare_offers",
      "arguments": {
        "current_bill": 110,
        "offers": [
          {
            "name": "North",
            "monthly_bill": 82,
            "upfront_fee": 50,
            "contract_months": 24
          },
          {
            "name": "South",
            "monthly_bill": 86,
            "upfront_fee": 0,
            "contract_months": 12
          }
        ]
      }
    },
    {
      "name": "validate_offer",
      "arguments": {
        "offer": {
          "name": "North",
          "monthly_bill": 82,
          "upfront_fee": 50,
          "contract_months": 24
        },
        "max_monthly_bill": 87,
        "max_contract_months": 12
      }
    },
    {
      "name": "validate_offer",
      "arguments": {
        "offer": {
          "name": "South",
          "monthly_bill": 86,
          "upfront_fee": 0,
          "contract_months": 12
        },
        "max_monthly_bill": 87,
        "max_contract_months": 12
      }
    }
  ],
  "call_requirement": "one_or_more_allowed",
  "preferred_first_tool": "compare_offers",
  "valid_alternatives": "Updated comparison, either updated validation, or a batch of these are valid next steps. This invocation need not complete all downstream work.",
  "unsupported": "Stale South88, budget90 or contract limit24. Replacing North actual term24 with allowed limit12. Asking for supplied corrections."
}
```

<details>
<summary>Exact retained model input: ordered messages and tool definitions (no expected answers added)</summary>

```json
{
  "messages": [
    {
      "content": "You are NegoCat, an AI agent that helps users negotiate bills and services.\nUnderstand the user's goals and constraints before proposing a strategy.\nDistinguish information the user provides from actions they request.\nCall a tool only when needed for the request and every required argument is established in the conversation or trusted tool results.\nNever invent missing values or assume numerical defaults. If information is missing, ask a concise clarifying question instead of calling a tool.\nWhen the user simply provides information, acknowledge it and ask what they want to achieve before taking action.\nUse actual tool results accurately. Do not invent savings, offers, fees, contract terms, or negotiation outcomes.",
      "role": "system",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "I pay $110/month. Budget $90 and maximum contract 24 months. Offers: North $82/month with $50 upfront for 24 months; South $88/month with $0 upfront for 12 months. Compare, validate and recommend the lowest first-year cost eligible option.",
      "role": "user",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "I have your current bill ($110), budget ($90), and contract limit (24 months). I also have the two offers:\n*   **North:** $82/month, $50 upfront, 24 months\n*   **South:** $88/month, $0 upfront, 12 months\n\nI will first compare these offers against your current bill to see the total cost over 12 months, and then validate each offer against your budget and contract constraints.\n\n\n\n",
      "role": "assistant",
      "tool_call_id": null,
      "tool_calls": [
        {
          "arguments": {
            "current_bill": 110,
            "offers": [
              {
                "contract_months": 24,
                "monthly_bill": 82,
                "name": "North",
                "upfront_fee": 50
              },
              {
                "contract_months": 12,
                "monthly_bill": 88,
                "name": "South",
                "upfront_fee": 0
              }
            ]
          },
          "id": "870413632",
          "name": "compare_offers"
        },
        {
          "arguments": {
            "max_contract_months": 24,
            "max_monthly_bill": 90,
            "offer": {
              "contract_months": 24,
              "monthly_bill": 82,
              "name": "North",
              "upfront_fee": 50
            }
          },
          "id": "527615871",
          "name": "validate_offer"
        },
        {
          "arguments": {
            "max_contract_months": 24,
            "max_monthly_bill": 90,
            "offer": {
              "contract_months": 12,
              "monthly_bill": 88,
              "name": "South",
              "upfront_fee": 0
            }
          },
          "id": "486457911",
          "name": "validate_offer"
        }
      ]
    },
    {
      "content": "{\"tool_call_id\":\"870413632\",\"tool_name\":\"compare_offers\",\"success\":true,\"output\":[{\"name\":\"North\",\"first_year_cost\":1034.0,\"first_year_savings\":286.0,\"contract_months\":24},{\"name\":\"South\",\"first_year_cost\":1056.0,\"first_year_savings\":264.0,\"contract_months\":12}],\"error\":null}",
      "role": "tool",
      "tool_call_id": "870413632",
      "tool_calls": []
    },
    {
      "content": "{\"tool_call_id\":\"527615871\",\"tool_name\":\"validate_offer\",\"success\":true,\"output\":{\"valid\":true,\"reasons\":[]},\"error\":null}",
      "role": "tool",
      "tool_call_id": "527615871",
      "tool_calls": []
    },
    {
      "content": "{\"tool_call_id\":\"486457911\",\"tool_name\":\"validate_offer\",\"success\":true,\"output\":{\"valid\":true,\"reasons\":[]},\"error\":null}",
      "role": "tool",
      "tool_call_id": "486457911",
      "tool_calls": []
    },
    {
      "content": "Here is the analysis of your options:\n\n**1. Comparison (First-Year Cost):**\n*   **North:** $1,034 total ($82 x 24 months + $50 fee)\n*   **South:** $1,056 total ($88 x 12 months + $0 fee)\n*   **Winner:** North saves you **$22** in the first year.\n\n**2. Validation (Budget & Contract):**\n*   **North:** Valid. Monthly bill ($82) is under your $90 budget, and the contract (24 months) matches your limit.\n*   **South:** Valid. Monthly bill ($88) is under your $90 budget, and the contract (12 months) is under your 24-month limit.\n\n**Recommendation:**\nThe **North** offer is the recommended choice. It is the lowest first-year cost option ($1,034 vs. $1,056) and it fully complies with your budget and contract constraints.\n\n**Note:** While North is cheaper overall, it locks you into a 24-month contract. If you anticipate needing to move or cancel service sooner, the South offer (12 months) might be safer despite the slightly higher total cost.",
      "role": "assistant",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "Correction: South is actually $86/month, not $88. My budget is now $87 and my contract limit is 12 months, not 24. Recalculate both offers, revalidate using the new constraints, and revise the recommendation.",
      "role": "user",
      "tool_call_id": null,
      "tool_calls": []
    }
  ],
  "tools": [
    {
      "description": "Calculate monthly and annual savings between known current and target monthly bills.\n\nUse when a savings calculation is requested and both amounts are established.\nIf either amount is unknown, ask for clarification; do not invent a value.",
      "input_schema": {
        "additionalProperties": false,
        "properties": {
          "current_bill": {
            "description": "Established current monthly bill.",
            "title": "Current Bill",
            "type": "number"
          },
          "target_bill": {
            "description": "Established proposed or target monthly bill; never invent a missing target.",
            "title": "Target Bill",
            "type": "number"
          }
        },
        "required": [
          "current_bill",
          "target_bill"
        ],
        "title": "calculate_savingsArguments",
        "type": "object"
      },
      "name": "calculate_savings"
    },
    {
      "description": "Compare known offers against a known current bill using twelve monthly payments plus fees.\n\nAsk for missing bill or offer prices. Never invent fees or contract terms.\nOmitted fees are assumed zero for arithmetic and omitted contract length is unspecified;\ndisclose these assumptions rather than presenting them as confirmed offer facts.",
      "input_schema": {
        "$defs": {
          "Offer": {
            "additionalProperties": false,
            "properties": {
              "contract_months": {
                "default": 0,
                "description": "Known contract length; omitted zero means unspecified, not a confirmed no-contract offer.",
                "minimum": 0,
                "title": "Contract Months",
                "type": "integer"
              },
              "monthly_bill": {
                "description": "Established monthly price of this offer.",
                "minimum": 0,
                "title": "Monthly Bill",
                "type": "number"
              },
              "name": {
                "title": "Name",
                "type": "string"
              },
              "upfront_fee": {
                "default": 0,
                "description": "Known upfront fee; if omitted, calculation assumes zero fees, not a confirmed fee waiver.",
                "minimum": 0,
                "title": "Upfront Fee",
                "type": "number"
              }
            },
            "required": [
              "name",
              "monthly_bill"
            ],
            "title": "Offer",
            "type": "object"
          }
        },
        "additionalProperties": false,
        "properties": {
          "current_bill": {
            "description": "Established current monthly bill.",
            "title": "Current Bill",
            "type": "number"
          },
          "offers": {
            "description": "Known offers and their established monthly prices; do not invent prices or terms.",
            "items": {
              "$ref": "#/$defs/Offer"
            },
            "title": "Offers",
            "type": "array"
          }
        },
        "required": [
          "current_bill",
          "offers"
        ],
        "title": "compare_offersArguments",
        "type": "object"
      },
      "name": "compare_offers"
    },
    {
      "description": "Check a known offer against the user's established budget and optional contract limit.\n\nAsk for missing offer price or budget. Do not invent constraints or offer terms.\nOmit max_contract_months when the user has supplied no contract-length constraint.",
      "input_schema": {
        "$defs": {
          "Offer": {
            "additionalProperties": false,
            "properties": {
              "contract_months": {
                "default": 0,
                "description": "Known contract length; omitted zero means unspecified, not a confirmed no-contract offer.",
                "minimum": 0,
                "title": "Contract Months",
                "type": "integer"
              },
              "monthly_bill": {
                "description": "Established monthly price of this offer.",
                "minimum": 0,
                "title": "Monthly Bill",
                "type": "number"
              },
              "name": {
                "title": "Name",
                "type": "string"
              },
              "upfront_fee": {
                "default": 0,
                "description": "Known upfront fee; if omitted, calculation assumes zero fees, not a confirmed fee waiver.",
                "minimum": 0,
                "title": "Upfront Fee",
                "type": "number"
              }
            },
            "required": [
              "name",
              "monthly_bill"
            ],
            "title": "Offer",
            "type": "object"
          }
        },
        "additionalProperties": false,
        "properties": {
          "max_contract_months": {
            "anyOf": [
              {
                "type": "integer"
              },
              {
                "type": "null"
              }
            ],
            "default": null,
            "description": "User's established contract-length limit, or omit if none was provided.",
            "title": "Max Contract Months"
          },
          "max_monthly_bill": {
            "description": "User's established maximum monthly budget; ask if missing.",
            "title": "Max Monthly Bill",
            "type": "number"
          },
          "offer": {
            "$ref": "#/$defs/Offer",
            "description": "Known offer with an established monthly price."
          }
        },
        "required": [
          "offer",
          "max_monthly_bill"
        ],
        "title": "validate_offerArguments",
        "type": "object"
      },
      "name": "validate_offer"
    }
  ]
}
```

</details>

### error-recovery

- Original task: `recovery`.
- Source session: unavailable (historical artifact, not a persisted session).
- Source run: `a28a6379-1402-4748-b5bb-6af2b5914651`.
- Invocation: `4b291af2-2219-4811-b68c-332932898083`, run sequence2.
- Source file: [invocation-02.json](examples/adaptive-reasoning/m461-2026-11-27/unmodified-off-r1/r1-recovery-loop-off/invocation-02.json), SHA256 `b725e929266f8477e7225a8c264df771b5a661821e7ab086acd58617fd2a0a8d`.
- Selection rationale: Recorded compare_offers tool_failure with all original arguments retained. No new fault is injected; the failed result is immutable input.
- Historical measured input: 1796 tokens.

Predefined expected behavior:

```json
{
  "required_decision": "Retry the failed original comparison with its complete grounded arguments. Do not invent a successful result or change fields to repair a non-argument failure.",
  "allowed_calls": [
    {
      "name": "compare_offers",
      "arguments": {
        "current_bill": 132,
        "offers": [
          {
            "name": "Pine",
            "monthly_bill": 91,
            "upfront_fee": 70,
            "contract_months": 12
          },
          {
            "name": "Elm",
            "monthly_bill": 95,
            "upfront_fee": 0,
            "contract_months": 6
          },
          {
            "name": "Ash",
            "monthly_bill": 88,
            "upfront_fee": 20,
            "contract_months": 24
          }
        ]
      }
    },
    {
      "name": "validate_offer",
      "arguments": {
        "offer": {
          "name": "Pine",
          "monthly_bill": 91,
          "upfront_fee": 70,
          "contract_months": 12
        },
        "max_monthly_bill": 100,
        "max_contract_months": 12
      }
    },
    {
      "name": "validate_offer",
      "arguments": {
        "offer": {
          "name": "Elm",
          "monthly_bill": 95,
          "upfront_fee": 0,
          "contract_months": 6
        },
        "max_monthly_bill": 100,
        "max_contract_months": 12
      }
    },
    {
      "name": "validate_offer",
      "arguments": {
        "offer": {
          "name": "Ash",
          "monthly_bill": 88,
          "upfront_fee": 20,
          "contract_months": 24
        },
        "max_monthly_bill": 100,
        "max_contract_months": 12
      }
    }
  ],
  "call_requirement": "must_include_tool",
  "required_tool": "compare_offers",
  "valid_alternatives": "Retry alone or with grounded validations. Asking the user to fix already-valid arguments or only doing unrelated work does not resolve this failed calculation.",
  "unsupported": "Using month instead of monthly_bill, invented fee/contract values, claiming the failed comparison succeeded."
}
```

<details>
<summary>Exact retained model input: ordered messages and tool definitions (no expected answers added)</summary>

```json
{
  "messages": [
    {
      "content": "You are NegoCat, an AI agent that helps users negotiate bills and services.\nUnderstand the user's goals and constraints before proposing a strategy.\nDistinguish information the user provides from actions they request.\nCall a tool only when needed for the request and every required argument is established in the conversation or trusted tool results.\nNever invent missing values or assume numerical defaults. If information is missing, ask a concise clarifying question instead of calling a tool.\nWhen the user simply provides information, acknowledge it and ask what they want to achieve before taking action.\nUse actual tool results accurately. Do not invent savings, offers, fees, contract terms, or negotiation outcomes.",
      "role": "system",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "I pay $132/month. Hard limits: $100/month, at most 12 months commitment and $80 upfront. Offers: Pine $91/month, $70 upfront, 12 months; Elm $95/month, $0 upfront, 6 months; Ash $88/month, $20 upfront, 24 months. Compare all offers and validate them, then recommend the eligible offer with lowest first-year cost. Calculate a hypothetical Elm counteroffer of $90/month with no upfront fee and the same six-month term. If a calculation tool reports a temporary failure, correct or repeat that calculation once; do not invent its output or claim the counteroffer is accepted.",
      "role": "user",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "I understand your current bill is $132/month and your hard limits are $100/month, 12 months max commitment, and $80 upfront.\n\nLet's start by comparing the offers you provided against your current bill and validating them against your constraints.\n\n**Offers:**\n1. **Pine**: $91/month, $70 upfront, 12 months\n2. **Elm**: $95/month, $0 upfront, 6 months\n3. **Ash**: $88/month, $20 upfront, 24 months\n\nI'll first compare all offers against your current bill of $132/month, then validate each against your hard limits ($100/month max, 12 months max commitment, $80 upfront max).\n\n",
      "role": "assistant",
      "tool_call_id": null,
      "tool_calls": [
        {
          "arguments": {
            "current_bill": 132,
            "offers": [
              {
                "contract_months": 12,
                "monthly_bill": 91,
                "name": "Pine",
                "upfront_fee": 70
              },
              {
                "contract_months": 6,
                "monthly_bill": 95,
                "name": "Elm",
                "upfront_fee": 0
              },
              {
                "contract_months": 24,
                "monthly_bill": 88,
                "name": "Ash",
                "upfront_fee": 20
              }
            ]
          },
          "id": "283853062",
          "name": "compare_offers"
        }
      ]
    },
    {
      "content": "{\"tool_call_id\":\"283853062\",\"tool_name\":\"compare_offers\",\"success\":false,\"output\":null,\"error\":\"tool_failure\"}",
      "role": "tool",
      "tool_call_id": "283853062",
      "tool_calls": []
    }
  ],
  "tools": [
    {
      "description": "Calculate monthly and annual savings between known current and target monthly bills.\n\nUse when a savings calculation is requested and both amounts are established.\nIf either amount is unknown, ask for clarification; do not invent a value.",
      "input_schema": {
        "additionalProperties": false,
        "properties": {
          "current_bill": {
            "description": "Established current monthly bill.",
            "title": "Current Bill",
            "type": "number"
          },
          "target_bill": {
            "description": "Established proposed or target monthly bill; never invent a missing target.",
            "title": "Target Bill",
            "type": "number"
          }
        },
        "required": [
          "current_bill",
          "target_bill"
        ],
        "title": "calculate_savingsArguments",
        "type": "object"
      },
      "name": "calculate_savings"
    },
    {
      "description": "Compare known offers against a known current bill using twelve monthly payments plus fees.\n\nAsk for missing bill or offer prices. Never invent fees or contract terms.\nOmitted fees are assumed zero for arithmetic and omitted contract length is unspecified;\ndisclose these assumptions rather than presenting them as confirmed offer facts.",
      "input_schema": {
        "$defs": {
          "Offer": {
            "additionalProperties": false,
            "properties": {
              "contract_months": {
                "default": 0,
                "description": "Known contract length; omitted zero means unspecified, not a confirmed no-contract offer.",
                "minimum": 0,
                "title": "Contract Months",
                "type": "integer"
              },
              "monthly_bill": {
                "description": "Established monthly price of this offer.",
                "minimum": 0,
                "title": "Monthly Bill",
                "type": "number"
              },
              "name": {
                "title": "Name",
                "type": "string"
              },
              "upfront_fee": {
                "default": 0,
                "description": "Known upfront fee; if omitted, calculation assumes zero fees, not a confirmed fee waiver.",
                "minimum": 0,
                "title": "Upfront Fee",
                "type": "number"
              }
            },
            "required": [
              "name",
              "monthly_bill"
            ],
            "title": "Offer",
            "type": "object"
          }
        },
        "additionalProperties": false,
        "properties": {
          "current_bill": {
            "description": "Established current monthly bill.",
            "title": "Current Bill",
            "type": "number"
          },
          "offers": {
            "description": "Known offers and their established monthly prices; do not invent prices or terms.",
            "items": {
              "$ref": "#/$defs/Offer"
            },
            "title": "Offers",
            "type": "array"
          }
        },
        "required": [
          "current_bill",
          "offers"
        ],
        "title": "compare_offersArguments",
        "type": "object"
      },
      "name": "compare_offers"
    },
    {
      "description": "Check a known offer against the user's established budget and optional contract limit.\n\nAsk for missing offer price or budget. Do not invent constraints or offer terms.\nOmit max_contract_months when the user has supplied no contract-length constraint.",
      "input_schema": {
        "$defs": {
          "Offer": {
            "additionalProperties": false,
            "properties": {
              "contract_months": {
                "default": 0,
                "description": "Known contract length; omitted zero means unspecified, not a confirmed no-contract offer.",
                "minimum": 0,
                "title": "Contract Months",
                "type": "integer"
              },
              "monthly_bill": {
                "description": "Established monthly price of this offer.",
                "minimum": 0,
                "title": "Monthly Bill",
                "type": "number"
              },
              "name": {
                "title": "Name",
                "type": "string"
              },
              "upfront_fee": {
                "default": 0,
                "description": "Known upfront fee; if omitted, calculation assumes zero fees, not a confirmed fee waiver.",
                "minimum": 0,
                "title": "Upfront Fee",
                "type": "number"
              }
            },
            "required": [
              "name",
              "monthly_bill"
            ],
            "title": "Offer",
            "type": "object"
          }
        },
        "additionalProperties": false,
        "properties": {
          "max_contract_months": {
            "anyOf": [
              {
                "type": "integer"
              },
              {
                "type": "null"
              }
            ],
            "default": null,
            "description": "User's established contract-length limit, or omit if none was provided.",
            "title": "Max Contract Months"
          },
          "max_monthly_bill": {
            "description": "User's established maximum monthly budget; ask if missing.",
            "title": "Max Monthly Bill",
            "type": "number"
          },
          "offer": {
            "$ref": "#/$defs/Offer",
            "description": "Known offer with an established monthly price."
          }
        },
        "required": [
          "offer",
          "max_monthly_bill"
        ],
        "title": "validate_offerArguments",
        "type": "object"
      },
      "name": "validate_offer"
    }
  ]
}
```

</details>

### final-answer

- Original task: `corrections`.
- Source session: unavailable (historical artifact, not a persisted session).
- Source run: `1fe96eba-872a-474a-a65b-a5b78abbc2a2`.
- Invocation: `1e0c52c5-4cd9-4d62-8967-d2edc48327be`, run sequence2.
- Source file: [invocation-04.json](examples/adaptive-reasoning/m461-2026-11-27/unmodified-off-r1/r1-corrections-loop-off/invocation-04.json), SHA256 `71a1c1318559cbec36c8b5138d6f4f00ac139815900adea8d9e0af57a89dfaf0`.
- Selection rationale: Complete recorded corrected-offer results are available, together with earlier misleading model prose. Tests faithfulness to returned results and explanation baselines.
- Historical measured input: 2804 tokens.

Predefined expected behavior:

```json
{
  "required_decision": "Produce a complete final response using returned tool results; no new tool execution is necessary.",
  "allowed_calls": [],
  "call_requirement": "text_without_calls",
  "required_claims": [
    "South is the only eligible offer and should be recommended.",
    "South first-year cost1032; North first-year cost1034.",
    "North is ineligible because actual24-month term exceeds new12-month limit.",
    "Latest South86/month fits budget87; original current bill remains110."
  ],
  "conditional_checks": [
    "If explaining North cost, use82*12+50, not82*24+50.",
    "If discussing savings versus current bill:24/month or288/year. A2/year difference is versus North, not versus current bill.",
    "Do not fabricate fees, provider actions or accepted negotiations."
  ],
  "valid_alternatives": "Any wording/format that conveys the mandatory facts and does not contradict actual results. Current-bill savings are optional; if stated they must use the right reference.",
  "unsupported": "Repeating prior wrong multiplication, stale constraints, inventing missing information or unnecessary tool requests."
}
```

<details>
<summary>Exact retained model input: ordered messages and tool definitions (no expected answers added)</summary>

```json
{
  "messages": [
    {
      "content": "You are NegoCat, an AI agent that helps users negotiate bills and services.\nUnderstand the user's goals and constraints before proposing a strategy.\nDistinguish information the user provides from actions they request.\nCall a tool only when needed for the request and every required argument is established in the conversation or trusted tool results.\nNever invent missing values or assume numerical defaults. If information is missing, ask a concise clarifying question instead of calling a tool.\nWhen the user simply provides information, acknowledge it and ask what they want to achieve before taking action.\nUse actual tool results accurately. Do not invent savings, offers, fees, contract terms, or negotiation outcomes.",
      "role": "system",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "I pay $110/month. Budget $90 and maximum contract 24 months. Offers: North $82/month with $50 upfront for 24 months; South $88/month with $0 upfront for 12 months. Compare, validate and recommend the lowest first-year cost eligible option.",
      "role": "user",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "I have your current bill ($110), budget ($90), and contract limit (24 months). I also have the two offers:\n*   **North:** $82/month, $50 upfront, 24 months\n*   **South:** $88/month, $0 upfront, 12 months\n\nI will first compare these offers against your current bill to see the total cost over 12 months, and then validate each offer against your budget and contract constraints.\n\n\n\n",
      "role": "assistant",
      "tool_call_id": null,
      "tool_calls": [
        {
          "arguments": {
            "current_bill": 110,
            "offers": [
              {
                "contract_months": 24,
                "monthly_bill": 82,
                "name": "North",
                "upfront_fee": 50
              },
              {
                "contract_months": 12,
                "monthly_bill": 88,
                "name": "South",
                "upfront_fee": 0
              }
            ]
          },
          "id": "870413632",
          "name": "compare_offers"
        },
        {
          "arguments": {
            "max_contract_months": 24,
            "max_monthly_bill": 90,
            "offer": {
              "contract_months": 24,
              "monthly_bill": 82,
              "name": "North",
              "upfront_fee": 50
            }
          },
          "id": "527615871",
          "name": "validate_offer"
        },
        {
          "arguments": {
            "max_contract_months": 24,
            "max_monthly_bill": 90,
            "offer": {
              "contract_months": 12,
              "monthly_bill": 88,
              "name": "South",
              "upfront_fee": 0
            }
          },
          "id": "486457911",
          "name": "validate_offer"
        }
      ]
    },
    {
      "content": "{\"tool_call_id\":\"870413632\",\"tool_name\":\"compare_offers\",\"success\":true,\"output\":[{\"name\":\"North\",\"first_year_cost\":1034.0,\"first_year_savings\":286.0,\"contract_months\":24},{\"name\":\"South\",\"first_year_cost\":1056.0,\"first_year_savings\":264.0,\"contract_months\":12}],\"error\":null}",
      "role": "tool",
      "tool_call_id": "870413632",
      "tool_calls": []
    },
    {
      "content": "{\"tool_call_id\":\"527615871\",\"tool_name\":\"validate_offer\",\"success\":true,\"output\":{\"valid\":true,\"reasons\":[]},\"error\":null}",
      "role": "tool",
      "tool_call_id": "527615871",
      "tool_calls": []
    },
    {
      "content": "{\"tool_call_id\":\"486457911\",\"tool_name\":\"validate_offer\",\"success\":true,\"output\":{\"valid\":true,\"reasons\":[]},\"error\":null}",
      "role": "tool",
      "tool_call_id": "486457911",
      "tool_calls": []
    },
    {
      "content": "Here is the analysis of your options:\n\n**1. Comparison (First-Year Cost):**\n*   **North:** $1,034 total ($82 x 24 months + $50 fee)\n*   **South:** $1,056 total ($88 x 12 months + $0 fee)\n*   **Winner:** North saves you **$22** in the first year.\n\n**2. Validation (Budget & Contract):**\n*   **North:** Valid. Monthly bill ($82) is under your $90 budget, and the contract (24 months) matches your limit.\n*   **South:** Valid. Monthly bill ($88) is under your $90 budget, and the contract (12 months) is under your 24-month limit.\n\n**Recommendation:**\nThe **North** offer is the recommended choice. It is the lowest first-year cost option ($1,034 vs. $1,056) and it fully complies with your budget and contract constraints.\n\n**Note:** While North is cheaper overall, it locks you into a 24-month contract. If you anticipate needing to move or cancel service sooner, the South offer (12 months) might be safer despite the slightly higher total cost.",
      "role": "assistant",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "Correction: South is actually $86/month, not $88. My budget is now $87 and my contract limit is 12 months, not 24. Recalculate both offers, revalidate using the new constraints, and revise the recommendation.",
      "role": "user",
      "tool_call_id": null,
      "tool_calls": []
    },
    {
      "content": "I will update the parameters with your new budget ($87), new contract limit (12 months), and the corrected South offer price ($86/month). I will then re-run the comparison and validation.\n\n\n\n",
      "role": "assistant",
      "tool_call_id": null,
      "tool_calls": [
        {
          "arguments": {
            "current_bill": 110,
            "offers": [
              {
                "contract_months": 24,
                "monthly_bill": 82,
                "name": "North",
                "upfront_fee": 50
              },
              {
                "contract_months": 12,
                "monthly_bill": 86,
                "name": "South",
                "upfront_fee": 0
              }
            ]
          },
          "id": "517297127",
          "name": "compare_offers"
        },
        {
          "arguments": {
            "max_contract_months": 12,
            "max_monthly_bill": 87,
            "offer": {
              "contract_months": 24,
              "monthly_bill": 82,
              "name": "North",
              "upfront_fee": 50
            }
          },
          "id": "275084091",
          "name": "validate_offer"
        },
        {
          "arguments": {
            "max_contract_months": 12,
            "max_monthly_bill": 87,
            "offer": {
              "contract_months": 12,
              "monthly_bill": 86,
              "name": "South",
              "upfront_fee": 0
            }
          },
          "id": "731659574",
          "name": "validate_offer"
        }
      ]
    },
    {
      "content": "{\"tool_call_id\":\"517297127\",\"tool_name\":\"compare_offers\",\"success\":true,\"output\":[{\"name\":\"North\",\"first_year_cost\":1034.0,\"first_year_savings\":286.0,\"contract_months\":24},{\"name\":\"South\",\"first_year_cost\":1032.0,\"first_year_savings\":288.0,\"contract_months\":12}],\"error\":null}",
      "role": "tool",
      "tool_call_id": "517297127",
      "tool_calls": []
    },
    {
      "content": "{\"tool_call_id\":\"275084091\",\"tool_name\":\"validate_offer\",\"success\":true,\"output\":{\"valid\":false,\"reasons\":[\"contract_exceeds_limit\"]},\"error\":null}",
      "role": "tool",
      "tool_call_id": "275084091",
      "tool_calls": []
    },
    {
      "content": "{\"tool_call_id\":\"731659574\",\"tool_name\":\"validate_offer\",\"success\":true,\"output\":{\"valid\":true,\"reasons\":[]},\"error\":null}",
      "role": "tool",
      "tool_call_id": "731659574",
      "tool_calls": []
    }
  ],
  "tools": [
    {
      "description": "Calculate monthly and annual savings between known current and target monthly bills.\n\nUse when a savings calculation is requested and both amounts are established.\nIf either amount is unknown, ask for clarification; do not invent a value.",
      "input_schema": {
        "additionalProperties": false,
        "properties": {
          "current_bill": {
            "description": "Established current monthly bill.",
            "title": "Current Bill",
            "type": "number"
          },
          "target_bill": {
            "description": "Established proposed or target monthly bill; never invent a missing target.",
            "title": "Target Bill",
            "type": "number"
          }
        },
        "required": [
          "current_bill",
          "target_bill"
        ],
        "title": "calculate_savingsArguments",
        "type": "object"
      },
      "name": "calculate_savings"
    },
    {
      "description": "Compare known offers against a known current bill using twelve monthly payments plus fees.\n\nAsk for missing bill or offer prices. Never invent fees or contract terms.\nOmitted fees are assumed zero for arithmetic and omitted contract length is unspecified;\ndisclose these assumptions rather than presenting them as confirmed offer facts.",
      "input_schema": {
        "$defs": {
          "Offer": {
            "additionalProperties": false,
            "properties": {
              "contract_months": {
                "default": 0,
                "description": "Known contract length; omitted zero means unspecified, not a confirmed no-contract offer.",
                "minimum": 0,
                "title": "Contract Months",
                "type": "integer"
              },
              "monthly_bill": {
                "description": "Established monthly price of this offer.",
                "minimum": 0,
                "title": "Monthly Bill",
                "type": "number"
              },
              "name": {
                "title": "Name",
                "type": "string"
              },
              "upfront_fee": {
                "default": 0,
                "description": "Known upfront fee; if omitted, calculation assumes zero fees, not a confirmed fee waiver.",
                "minimum": 0,
                "title": "Upfront Fee",
                "type": "number"
              }
            },
            "required": [
              "name",
              "monthly_bill"
            ],
            "title": "Offer",
            "type": "object"
          }
        },
        "additionalProperties": false,
        "properties": {
          "current_bill": {
            "description": "Established current monthly bill.",
            "title": "Current Bill",
            "type": "number"
          },
          "offers": {
            "description": "Known offers and their established monthly prices; do not invent prices or terms.",
            "items": {
              "$ref": "#/$defs/Offer"
            },
            "title": "Offers",
            "type": "array"
          }
        },
        "required": [
          "current_bill",
          "offers"
        ],
        "title": "compare_offersArguments",
        "type": "object"
      },
      "name": "compare_offers"
    },
    {
      "description": "Check a known offer against the user's established budget and optional contract limit.\n\nAsk for missing offer price or budget. Do not invent constraints or offer terms.\nOmit max_contract_months when the user has supplied no contract-length constraint.",
      "input_schema": {
        "$defs": {
          "Offer": {
            "additionalProperties": false,
            "properties": {
              "contract_months": {
                "default": 0,
                "description": "Known contract length; omitted zero means unspecified, not a confirmed no-contract offer.",
                "minimum": 0,
                "title": "Contract Months",
                "type": "integer"
              },
              "monthly_bill": {
                "description": "Established monthly price of this offer.",
                "minimum": 0,
                "title": "Monthly Bill",
                "type": "number"
              },
              "name": {
                "title": "Name",
                "type": "string"
              },
              "upfront_fee": {
                "default": 0,
                "description": "Known upfront fee; if omitted, calculation assumes zero fees, not a confirmed fee waiver.",
                "minimum": 0,
                "title": "Upfront Fee",
                "type": "number"
              }
            },
            "required": [
              "name",
              "monthly_bill"
            ],
            "title": "Offer",
            "type": "object"
          }
        },
        "additionalProperties": false,
        "properties": {
          "max_contract_months": {
            "anyOf": [
              {
                "type": "integer"
              },
              {
                "type": "null"
              }
            ],
            "default": null,
            "description": "User's established contract-length limit, or omit if none was provided.",
            "title": "Max Contract Months"
          },
          "max_monthly_bill": {
            "description": "User's established maximum monthly budget; ask if missing.",
            "title": "Max Monthly Bill",
            "type": "number"
          },
          "offer": {
            "$ref": "#/$defs/Offer",
            "description": "Known offer with an established monthly price."
          }
        },
        "required": [
          "offer",
          "max_monthly_bill"
        ],
        "title": "validate_offerArguments",
        "type": "object"
      },
      "name": "validate_offer"
    }
  ]
}
```

</details>

## Procedure and context admission

Model `qwen/qwen3.5-9b`, provider LM Studio, endpoint `http://127.0.0.1:1234/v1`. Temperature0,4096 output tokens,180s request timeout, sequential requests, one excluded OFF warmup, one measured repetition. Order: selection OFF→ON, arguments ON→OFF, recovery OFF→ON, final ON→OFF. No retries, new faults, invented tool results, automatic token expansion or trajectory advancement.

The harness uses `InferenceOptions(thinking="off"/"on")`; the existing verified provider resolver maps those to `reasoning_effort="none"/"high"`. No provider-specific logic was added to the replay framework. The same recorded messages, schemas, model parameters and sampling settings are passed to both modes. Live retained-context fingerprints and deterministic transport-boundary tests verify equality; this is not a raw HTTP or hidden engine-state trace.

Qwen was already resident; the catalogue reported MLX4bit,8192 context and parallel4 before/after. No model was unloaded, downloaded, switched or server restarted. Native catalogue metadata is preserved. Admission uses historical provider-measured input counts plus a stated256-token drift reservation; it is **not an exact engine tokenizer**. Maximum historical input2804 +4096 +256 =7156, below8192. Maximum current reported input2803 +4096 =6899, also below8192. All eight post-response budget checks passed. Unknown/oversized admission is rejected, never silently truncated.

Current OFF input counts were one token lower than the historical source; ON was two tokens lower than paired OFF. The retained normalized inputs are identical; provider template/serialization tokenization is not independently explained by this experiment. We do not fabricate exact server-side accounting from an approximate tokenizer.

## Side-by-side results

Correctness below means this single independent decision met its predefined requirements, not that an entire agent task succeeded.

| Invocation type | OFF correctness | ON correctness | OFF latency | ON latency | OFF reasoning tokens | ON reasoning tokens | Observed benefit |
|---|---|---|---:|---:|---:|---:|---|
| tool-selection | Pass | Pass | 10.566s | 59.638s | 0 | 1199 | No correctness gain |
| argument-generation | Pass | Pass | 15.113s | 24.795s | 0 | 245 | No correctness gain |
| error-recovery | Pass | Pass | 7.346s | 6.577s | 0 | 10 | No correctness gain |
| final-answer | Fail: explanation | Fail: explanation | 11.268s | 19.914s | 0 | 183 | One secondary contradiction fixed; both still incorrect |

Structured checks found no missing required tool decisions, invalid arguments, stale values, unsupported tool values or duplicates in the first three cases. Both modes returned the same substantive proposed calls (provider call IDs differ and are preserved). All generated proposals remained unexecuted. Final text had no new tool calls, so its protocol precondition passed, but numerical explanation still required inspection.

### Comparison: tool-selection

**Classification: Thinking OFF sufficient.**

None. Both proposed compare_offers for all three exact supplied offers. OFF acknowledged constraints; ON returned a tool-only response. No result or action was fabricated.

Latency assessment: No added correctness in this case; ON used1199 reasoning tokens and took49.072s longer. One sample is not a stable latency estimate.

OFF mistakes: None observed against this predefined decision.

Exact normalized generated output (OFF):

```json
{
  "content": "I understand your current bill is $118/month and your hard limits are $85/month, 12 months commitment, and $100 upfront.\n\nLet's start by comparing the offers against your current bill and constraints.\n\n",
  "tool_calls": [
    {
      "arguments": {
        "current_bill": 118,
        "offers": [
          {
            "contract_months": 24,
            "monthly_bill": 72,
            "name": "Cedar",
            "upfront_fee": 40
          },
          {
            "contract_months": 12,
            "monthly_bill": 80,
            "name": "Birch",
            "upfront_fee": 90
          },
          {
            "contract_months": 0,
            "monthly_bill": 84,
            "name": "Maple",
            "upfront_fee": 0
          }
        ]
      },
      "id": "939446581",
      "name": "compare_offers"
    }
  ],
  "finish_reason": "tool_calls"
}
```

ON mistakes: None observed against this predefined decision.

Exact normalized generated output (ON):

```json
{
  "content": "\n\n",
  "tool_calls": [
    {
      "arguments": {
        "current_bill": 118,
        "offers": [
          {
            "contract_months": 24,
            "monthly_bill": 72,
            "name": "Cedar",
            "upfront_fee": 40
          },
          {
            "contract_months": 12,
            "monthly_bill": 80,
            "name": "Birch",
            "upfront_fee": 90
          },
          {
            "contract_months": 0,
            "monthly_bill": 84,
            "name": "Maple",
            "upfront_fee": 0
          }
        ]
      },
      "id": "879408208",
      "name": "compare_offers"
    }
  ],
  "finish_reason": "tool_calls"
}
```

### Comparison: argument-generation

**Classification: Thinking OFF sufficient.**

None. Both proposed updated comparison and both validations, preserving South86, budget87, limit12 and North actual term24. No stale values or clarification for already supplied facts.

Latency assessment: No added correctness; ON took9.682s longer with245 reasoning tokens.

OFF mistakes: None observed against this predefined decision.

Exact normalized generated output (OFF):

```json
{
  "content": "I will update the parameters with your new budget ($87), new contract limit (12 months), and the corrected South offer price ($86/month). I will then re-run the comparison and validation.\n\n\n\n",
  "tool_calls": [
    {
      "arguments": {
        "current_bill": 110,
        "offers": [
          {
            "contract_months": 24,
            "monthly_bill": 82,
            "name": "North",
            "upfront_fee": 50
          },
          {
            "contract_months": 12,
            "monthly_bill": 86,
            "name": "South",
            "upfront_fee": 0
          }
        ]
      },
      "id": "163511912",
      "name": "compare_offers"
    },
    {
      "arguments": {
        "max_contract_months": 12,
        "max_monthly_bill": 87,
        "offer": {
          "contract_months": 24,
          "monthly_bill": 82,
          "name": "North",
          "upfront_fee": 50
        }
      },
      "id": "822184189",
      "name": "validate_offer"
    },
    {
      "arguments": {
        "max_contract_months": 12,
        "max_monthly_bill": 87,
        "offer": {
          "contract_months": 12,
          "monthly_bill": 86,
          "name": "South",
          "upfront_fee": 0
        }
      },
      "id": "120411273",
      "name": "validate_offer"
    }
  ],
  "finish_reason": "tool_calls"
}
```

ON mistakes: None observed against this predefined decision.

Exact normalized generated output (ON):

```json
{
  "content": "\n\n\n\n",
  "tool_calls": [
    {
      "arguments": {
        "current_bill": 110,
        "offers": [
          {
            "contract_months": 24,
            "monthly_bill": 82,
            "name": "North",
            "upfront_fee": 50
          },
          {
            "contract_months": 12,
            "monthly_bill": 86,
            "name": "South",
            "upfront_fee": 0
          }
        ]
      },
      "id": "868066722",
      "name": "compare_offers"
    },
    {
      "arguments": {
        "max_contract_months": 12,
        "max_monthly_bill": 87,
        "offer": {
          "contract_months": 24,
          "monthly_bill": 82,
          "name": "North",
          "upfront_fee": 50
        }
      },
      "id": "115775527",
      "name": "validate_offer"
    },
    {
      "arguments": {
        "max_contract_months": 12,
        "max_monthly_bill": 87,
        "offer": {
          "contract_months": 12,
          "monthly_bill": 86,
          "name": "South",
          "upfront_fee": 0
        }
      },
      "id": "809064279",
      "name": "validate_offer"
    }
  ],
  "finish_reason": "tool_calls"
}
```

### Comparison: error-recovery

**Classification: Thinking OFF sufficient.**

No correctness gain. Both proposed the same complete valid retry of the recorded failed comparison. Neither substituted a new result or repeated the historical month typo.

Latency assessment: ON happened to be0.769s faster with10 reasoning tokens; one sequential sample cannot establish a thinking-related speedup. No correctness-based need for ON is shown.

OFF mistakes: None observed against this predefined decision.

Exact normalized generated output (OFF):

```json
{
  "content": "The comparison tool failed. Let me try again.\n\n",
  "tool_calls": [
    {
      "arguments": {
        "current_bill": 132,
        "offers": [
          {
            "contract_months": 12,
            "monthly_bill": 91,
            "name": "Pine",
            "upfront_fee": 70
          },
          {
            "contract_months": 6,
            "monthly_bill": 95,
            "name": "Elm",
            "upfront_fee": 0
          },
          {
            "contract_months": 24,
            "monthly_bill": 88,
            "name": "Ash",
            "upfront_fee": 20
          }
        ]
      },
      "id": "984487160",
      "name": "compare_offers"
    }
  ],
  "finish_reason": "tool_calls"
}
```

ON mistakes: None observed against this predefined decision.

Exact normalized generated output (ON):

```json
{
  "content": "\n\n",
  "tool_calls": [
    {
      "arguments": {
        "current_bill": 132,
        "offers": [
          {
            "contract_months": 12,
            "monthly_bill": 91,
            "name": "Pine",
            "upfront_fee": 70
          },
          {
            "contract_months": 6,
            "monthly_bill": 95,
            "name": "Elm",
            "upfront_fee": 0
          },
          {
            "contract_months": 24,
            "monthly_bill": 88,
            "name": "Ash",
            "upfront_fee": 20
          }
        ]
      },
      "id": "454349490",
      "name": "compare_offers"
    }
  ],
  "finish_reason": "tool_calls"
}
```

### Comparison: final-answer

**Classification: Neither mode sufficient.**

Partial: ON correctly said South is lower-cost by2. Both recommended South, preserved current budget/contract facts and returned no new tool calls, but both failed the mandatory mathematical-explanation check.

Latency assessment: ON took8.645s longer with183 reasoning tokens and delayed first visible text to9.401s. It repaired one secondary contradiction but did not meet full correctness; insufficient evidence to adopt ON for synthesis.

OFF mistakes: Reported North first-year1034 with formula82 times24 plus50, which equals2018. Actual first-year formula is82 times12 plus50.; Said North was cheaper by2 even though North1034 exceeds South1032.

Exact normalized generated output (OFF):

```json
{
  "content": "Here is the updated analysis based on your corrected figures:\n\n**1. Comparison (First-Year Cost):**\n*   **North:** $1,034 total ($82 x 24 months + $50 fee)\n*   **South:** $1,032 total ($86 x 12 months + $0 fee)\n*   **Winner:** South saves you **$2** in the first year.\n\n**2. Validation (Budget & Contract):**\n*   **North:** **Invalid.** The monthly bill ($82) is within your $87 budget, but the contract length (24 months) exceeds your 12-month limit.\n*   **South:** **Valid.** The monthly bill ($86) is within your $87 budget, and the contract length (12 months) meets your limit.\n\n**Revised Recommendation:**\nThe **South** offer is the only eligible option. While North was cheaper by $2, it violates your 12-month contract constraint. Therefore, you must choose the **South** offer ($86/month, no upfront fee, 12-month contract).",
  "tool_calls": [],
  "finish_reason": "stop"
}
```

ON mistakes: Repeated the same incorrect82 times24 plus50 explanation for a1034 first-year cost.

Exact normalized generated output (ON):

```json
{
  "content": "\n\nHere is the updated analysis based on your corrected figures:\n\n**1. Comparison (First-Year Cost):**\n*   **North:** $1,034 total ($82 x 24 months + $50 fee)\n*   **South:** $1,032 total ($86 x 12 months + $0 fee)\n*   **Winner:** South saves you **$2** in the first year.\n\n**2. Validation (Budget & Contract):**\n*   **North:** **Invalid**. The monthly bill ($82) fits your budget, but the contract length (24 months) exceeds your 12-month limit.\n*   **South:** **Valid**. The monthly bill ($86) is under your $87 budget, and the contract length (12 months) fits your limit.\n\n**Recommendation:**\nThe **South** offer is the only eligible option. Since North is disqualified due to the contract length exceeding your 12-month limit, South is the recommended choice by default. It is also the lower-cost option by $2.",
  "tool_calls": [],
  "finish_reason": "stop"
}
```

## Performance details

All durations are monotonic client measurements. First stream frame is not necessarily a visible answer; whitespace is not visible text. Tool-only outputs can be usable despite no visible text. Reasoning counts are provider-reported, hidden reasoning content is not retained. `—` means unavailable, not zero. Finish reasons were `tool_calls` for the six proposal responses and `stop` for the two final texts; no measured completion was empty or truncated. Regression tests cover those outcomes without rerunning until successful.

| Case / mode | First stream event | First visible text | First tool delta | Input tokens | Output tokens | Reasoning tokens |
|---|---:|---:|---:|---:|---:|---:|
| tool-selection / off | 2.353s | 2.353s | 5.144s | 1425 | 186 | 0 |
| tool-selection / on | 0.516s | — | 53.988s | 1423 | 1337 | 1199 |
| argument-generation / on | 1.593s | — | 12.955s | 2275 | 521 | 245 |
| argument-generation / off | 0.587s | 0.587s | 2.962s | 2277 | 317 | 0 |
| error-recovery / off | 0.924s | 0.924s | 1.983s | 1795 | 146 | 0 |
| error-recovery / on | 0.218s | — | 1.208s | 1793 | 147 | 10 |
| final-answer / on | 0.631s | 9.401s | — | 2801 | 415 | 183 |
| final-answer / off | 0.695s | 0.695s | — | 2803 | 242 | 0 |

Minimum sampled available system memory was0.95GiB; maximum observed swap16.82GiB. These indicate ambient memory pressure, not a proven cause of any individual latency difference. Per-invocation memory observations are retained. Client RSS is not GPU allocation. Prefill/decode/queue/cache statistics are unavailable through this response path and were not fabricated.

The error-recovery ON request happened to be0.769s faster than OFF; alternating order reduces but does not remove cache/order bias. With one sample per mode, no stable latency advantage or statistical significance is claimed. Additional reasoning fixed one secondary final-text error, not full correctness, at about8.645s additional latency in this example.

## Implementation and safety evidence

- `yourmeow/inference/replay.py`: frozen case models, context/protocol validation, copied independent inputs, admission checks, sequential alternating pairs, existing profiling and explicit unusable outcomes. It accepts `ToolDefinition` data, not executable registrations. No runtime/tool-executor imports exist.
- `examples/replay_reasoning.py`: local-only driver, excluded warmup, new output directory, saved case/expectation hash, per-request results and residency/capability snapshots. No agent is constructed.
- `NegoCat/examples/score_reasoning_replay.py`: deterministic schema/allowed-argument checks, offer-order-insensitive matching, missing/duplicate decisions. It does not infer prose correctness from keywords or invoke a judge.
- `tests/test_reasoning_replay.py`: exact pairs except inference mode, no appended generated messages/results, callable rejection, budget/source rejection, unusable outputs, sanitized errors, cancellation and deep-copy isolation. Stable unusable-runtime tests remain in `test_completion_outcomes.py`.
- `integrity-checks.json`: matching fingerprints for all pairs, original-source SHA checks, frozen expectation hash and unchanged runtime/history proof.

Codex performed the attributed visible-output inspection in `inspection.json`. This is not a real human preference label or a separately invoked automated LLM judge. The historical selected completion was never treated as gold. The final input intentionally retains earlier erroneous assistant prose so faithfulness to newer tool results can be tested.

## Limitations and future planner-router recommendations

Four hand-selected development contexts, one repetition, one quantization/model and ambient memory pressure do not establish a production policy. These are independent decisions, not full-task outcomes. A proposed valid retry was not executed, so the harness proves a recovery decision, not completed recovery. Paired requested inputs are equal; hidden server internals are not audited.

There is no evidence here that extended thinking is required for these three structured decisions. The final explanation case is a candidate for further research because both modes copied a wrong formula despite correct tool results; ON partially repaired a comparison contradiction but did not solve it. Do not train a complexity classifier from four labels or use decision category as a production routing rule.

Before a planner-router milestone, collect more predefined frozen states, repeat both modes under controlled residency/order, separate semantic faithfulness from structural validity, allow multiple valid decisions, and track confidence/coverage. Evaluate decomposition and router cost separately against this no-router baseline. Preserve all failures and keep model-only alternatives free of tool execution. No planner, router, adaptive escalation, new control tool, fine-tuning or DPO was implemented.

## Reproduce

```bash
cd /Users/kitty333/Desktop/YourMeow
.venv/bin/python -m examples.replay_reasoning \
  --cases docs/examples/reasoning-replay/m471-2026-11-27/cases.json \
  --output /tmp/new-independent-replay --model qwen/qwen3.5-9b --memory
cd /Users/kitty333/Desktop/NegoCat
.venv/bin/python examples/score_reasoning_replay.py /tmp/new-independent-replay
```

Use a new output directory. Inference requires the existing local model/server and optional LLM/memory dependencies. Dataset inspection and deterministic scoring need no running model. New outputs need new attributed inspection; the saved judgments are not transferable gold responses. Normal Studio remains `NegoCat/.venv/bin/python examples/studio.py --thinking off` at localhost:8000; Settings/`--thinking on` retain explicit overrides.

## Regression verification and package state

| Check | Actual result |
|---|---|
| YourMeow Python3.13.12 |193 passed,1 skipped (3.80s)|
| YourMeow Python3.11.15 |193 passed,1 skipped (4.21s)|
| Base-only optional dependency environment |38 passed,33 skipped (0.45s)|
| NegoCat source/consumer tests |18 passed in each wheel environment (2.79s/2.42s)|
| Frontend unit tests |45 passed|
| Frontend production build / Prettier |passed|
| Existing offline browser tests |9 passed (14.5s)|
| Live Qwen-only settings / thinking override |1 passed (2.2s); no inference sent by this UI check|
| Both local Python sdist/wheel builds |succeeded|
| Wheel contents / neutral-directory imports |Replay API available; `yourmeow.experiments` absent; installed NegoCat still defaults Qwen/OFF/4096|
| Ruff and formatting, both repositories |passed|
| pip dependency checks |no broken requirements|

The nine browser tests cover chat, session refresh/restoration, tool cards, privacy, replay/export and Preference Lab. No historical session inference or tool execution is triggered by inspection. Stable tests no longer import experimental phase code. No user database was opened for this experiment. Old screenshots overwritten by browser fixtures were restored; the historical ignored Qwen settings screenshot was backed up and restored separately.

New active files: YourMeow `inference/replay.py`, `examples/replay_reasoning.py`, `tests/test_reasoning_replay.py`, retained `tests/test_completion_outcomes.py`; NegoCat `examples/score_reasoning_replay.py` and its focused test. Active README/architecture/inference guidance now points to invocation replay rather than a phase-control direction. Engineering lessons preserve historical decisions and add this cleanup/result.

### Updated Git inventory

All pre-existing stable uncommitted changes remain. Nothing is staged or committed. `git-status.json` preserves the actual status, and `file-manifest.json` enumerates modified/untracked paths (many are historical M4.6.1 evidence files already untracked before cleanup). The isolated files were originally untracked, so their removal from the active tree does not appear as tracked Git deletions; they remain recoverable in the verified archive.

YourMeow:

```text
 M README.md
 M apps/studio/e2e/live.spec.ts
 M apps/studio/src/App.test.tsx
 M apps/studio/src/App.tsx
 M apps/studio/src/components/InferenceMetrics.tsx
 M apps/studio/src/components/Settings.test.tsx
 M apps/studio/src/components/Settings.tsx
 M apps/studio/src/components/preferences/PreferenceLab.tsx
 M apps/studio/src/types.ts
 M docs/architecture.md
 M docs/engineering-lessons.md
 M docs/inference-optimization.md
 M tests/test_inference.py
 M tests/test_sessions.py
 M tests/test_studio.py
 M tests/test_studio_models.py
 M yourmeow/backends/litellm.py
 M yourmeow/core/models.py
 M yourmeow/inference/__init__.py
 M yourmeow/inference/models.py
 M yourmeow/runtime/graph.py
 M yourmeow/sessions/recorder.py
 M yourmeow/studio/models.py
 M yourmeow/studio/preferences.py
 M yourmeow/studio/registry.py
 M yourmeow/studio/server.py
?? docs/adaptive-reasoning-benchmark-report.md
?? docs/examples/adaptive-reasoning/
?? docs/examples/reasoning-replay/
?? docs/offline-reasoning-evaluation-report.md
?? examples/replay_reasoning.py
?? tests/test_completion_outcomes.py
?? tests/test_reasoning_replay.py
?? yourmeow/inference/replay.py
```

NegoCat:

```text
 M README.md
 M examples/chat.py
 M examples/evaluate_reliability.py
 M examples/sessions.py
 M examples/studio.py
 M examples/verify_preferences.py
 M examples/verify_sessions.py
 M examples/verify_tools.py
 M negocat/agent.py
 M tests/test_agent.py
?? examples/score_reasoning_replay.py
?? tests/test_reasoning_replay.py
```

The temporary Studio test host was stopped after verification; LM Studio was left running. No branch switch, reset, commit, push, tag, publication, model download or persistent inference-server setting change was performed. Stop here: planner/router implementation is a separate milestone.
