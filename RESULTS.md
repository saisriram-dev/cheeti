# Cheeti parser eval — test_set.csv (75 rows, today = 2026-11-29, run on 2026-12-12)

Raw = labels as written. Normalised = labels put in canonical form first: areas compared through their aliases (KPHB = Kukatpally, hitechcity = Hitech City); plural tenant words (bachelors = bachelor, families = family); furnishing words (fully = full, semi-furnished = semi, nil/nill = unfurnished); deposit given as months ('3months') = months x the row's rent; case and spaces.
Wrong-but-green = checked fields shown green with a wrong value (includes values invented for fields that should stay empty). Wrong but amber/red = wrong values the chips flag for checking.

Held-out v2 (15 rows) was written by a teammate after F07, kept secret from the coding agent, and added only after the parser freeze.

## Summary

| Group | Rows | Field accuracy (raw) | Field accuracy (normalised) | Exact rows | Wrong-but-green | Wrong but amber/red (caught) |
|---|---|---|---|---|---|---|
| all | 75 | 98% (428/437) | 98% (428/437) | 89% (67/75) | 0% (2/437) | 0% (1/437) |
| dev | 50 | 100% (287/287) | 100% (287/287) | 100% (50/50) | 0% (0/287) | 0% (0/287) |
| heldout | 10 | 92% (60/65) | 92% (60/65) | 50% (5/10) | 3% (2/65) | 0% (0/65) |
| en | 29 | 98% (168/172) | 98% (168/172) | 86% (25/29) | 1% (1/172) | 0% (0/172) |
| hi-en | 15 | 98% (83/85) | 98% (83/85) | 93% (14/15) | 0% (0/85) | 1% (1/85) |
| te-en | 31 | 98% (177/180) | 98% (177/180) | 90% (28/31) | 1% (1/180) | 0% (0/180) |

## Per-field accuracy

| Field (normalised) | all | dev | heldout | en | hi-en | te-en |
|---|---|---|---|---|---|---|
| area_sqft | 100% (16/16) | 100% (12/12) | 100% (1/1) | 100% (8/8) | 100% (3/3) | 100% (5/5) |
| available_from | 100% (9/9) | 100% (9/9) | – | 100% (3/3) | 100% (2/2) | 100% (4/4) |
| bhk | 100% (75/75) | 100% (50/50) | 100% (10/10) | 100% (29/29) | 100% (15/15) | 100% (31/31) |
| budget | 100% (7/7) | 100% (7/7) | – | 100% (3/3) | 100% (2/2) | 100% (2/2) |
| deal | 94% (16/17) | 100% (12/12) | – | 100% (6/6) | 75% (3/4) | 100% (7/7) |
| deposit | 100% (23/23) | 100% (15/15) | 100% (1/1) | 100% (9/9) | 100% (4/4) | 100% (10/10) |
| facing | 100% (13/13) | 100% (6/6) | 100% (2/2) | 100% (5/5) | 100% (3/3) | 100% (5/5) |
| floor | 100% (26/26) | 100% (13/13) | 100% (8/8) | 100% (11/11) | 100% (4/4) | 100% (11/11) |
| furnishing | 100% (21/21) | 100% (11/11) | 100% (5/5) | 100% (9/9) | 100% (3/3) | 100% (9/9) |
| localities | 100% (7/7) | 100% (7/7) | – | 100% (3/3) | 100% (2/2) | 100% (2/2) |
| locality | 99% (67/68) | 100% (43/43) | 90% (9/10) | 100% (26/26) | 100% (13/13) | 97% (28/29) |
| maintenance | 91% (10/11) | 100% (4/4) | 80% (4/5) | 80% (4/5) | 100% (1/1) | 100% (5/5) |
| move_in | 100% (4/4) | 100% (4/4) | – | 100% (2/2) | 100% (1/1) | 100% (1/1) |
| name | 100% (7/7) | 100% (7/7) | – | 100% (3/3) | 100% (2/2) | 100% (2/2) |
| owner_name | 100% (2/2) | 100% (2/2) | – | 100% (1/1) | – | 100% (1/1) |
| parking | 100% (24/24) | 100% (15/15) | 100% (6/6) | 100% (8/8) | 100% (5/5) | 100% (11/11) |
| phone_masked | 100% (2/2) | 100% (2/2) | – | 100% (1/1) | – | 100% (1/1) |
| price | 94% (15/16) | 100% (10/10) | 100% (1/1) | 100% (6/6) | 75% (3/4) | 100% (6/6) |
| property_type | 100% (7/7) | 100% (7/7) | – | 100% (3/3) | 100% (2/2) | 100% (2/2) |
| rent | 91% (48/53) | 100% (34/34) | 67% (6/9) | 85% (17/20) | 100% (9/9) | 92% (22/24) |
| tenant | 100% (29/29) | 100% (17/17) | 100% (7/7) | 100% (11/11) | 100% (6/6) | 100% (12/12) |

## Dev failures (heldout details are hidden on purpose)

All dev fields correct.
