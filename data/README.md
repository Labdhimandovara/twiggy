# Local Dataset Setup

The raw `twiggy_genie_v1` dataset is intentionally excluded from Git (`data/raw/` is in `.gitignore`) until redistribution permissions are confirmed.

## Setup Instructions
1. Obtain `twiggy_genie_v1.zip` from the India AI Open Round 2 materials.
2. Extract it into `data/raw/twiggy_genie_v1/` so the following files exist:
   - `data/raw/twiggy_genie_v1/restaurants.json`
   - `data/raw/twiggy_genie_v1/restaurants.csv`
   - `data/raw/twiggy_genie_v1/dishes.json`
   - `data/raw/twiggy_genie_v1/dishes.csv`
   - `data/raw/twiggy_genie_v1/intents.json`
   - `data/raw/twiggy_genie_v1/README.md`
3. Verify the dataset integrity by running:
   ```bash
   python scripts/audit_dataset.py
   ```
