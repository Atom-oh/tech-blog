# Data

| Field | Meaning | Class |
|---|---|---|
| `id` | random order number | internal |
| `client` | name of the calling program, never returned by the API | internal |
| `item`, `quantity` | product code and count | internal |
| `status` | `PENDING`, `CONFIRMED`, `CANCELLED` | internal |
| `created_at`, `updated_at` | UTC, ISO 8601 | internal |

No personal, health or payment data is accepted or stored. The data is outside residency rules (GDPR, PIPA), and callers may pass it to a model in any Region.
Reads are strongly consistent except the list, which can lag by about a second; `as_of` in the answer is the time of the read.
