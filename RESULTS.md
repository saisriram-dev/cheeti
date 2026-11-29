# Cheeti parser eval — test_set.csv (30 rows, today = 2026-11-29)

Wrong-but-green = checked fields shown green with a wrong value (includes values invented for fields that should stay empty).

## Summary

| Group   | Rows | Field accuracy | Exact-row accuracy | Wrong-but-green |
| ------- | ---- | -------------- | ------------------ | --------------- |
| all     | 30   | 91% (173/190)  | 70% (21/30)        | 5% (10/190)     |
| dev     | 20   | 100% (125/125) | 100% (20/20)       | 0% (0/125)      |
| heldout | 10   | 74% (48/65)    | 10% (1/10)         | 15% (10/65)     |
| en      | 14   | 90% (83/92)    | 71% (10/14)        | 7% (6/92)       |
| te-en   | 16   | 92% (90/98)    | 69% (11/16)        | 4% (4/98)       |

## Per-field accuracy

| Field          | all          | dev          | heldout      | en           | te-en        |
| -------------- | ------------ | ------------ | ------------ | ------------ | ------------ |
| area_sqft      | 100% (6/6)   | 100% (5/5)   | 100% (1/1)   | 100% (4/4)   | 100% (2/2)   |
| available_from | 100% (4/4)   | 100% (4/4)   | –            | 100% (2/2)   | 100% (2/2)   |
| bhk            | 100% (30/30) | 100% (20/20) | 100% (10/10) | 100% (14/14) | 100% (16/16) |
| budget         | 100% (2/2)   | 100% (2/2)   | –            | 100% (1/1)   | 100% (1/1)   |
| deal           | 100% (6/6)   | 100% (6/6)   | –            | 100% (3/3)   | 100% (3/3)   |
| deposit        | 90% (9/10)   | 100% (9/9)   | 0% (0/1)     | 100% (5/5)   | 80% (4/5)    |
| facing         | 100% (5/5)   | 100% (3/3)   | 100% (2/2)   | 100% (3/3)   | 100% (2/2)   |
| floor          | 100% (14/14) | 100% (6/6)   | 100% (8/8)   | 100% (7/7)   | 100% (7/7)   |
| furnishing     | 80% (8/10)   | 100% (5/5)   | 60% (3/5)    | 60% (3/5)    | 100% (5/5)   |
| localities     | 100% (2/2)   | 100% (2/2)   | –            | 100% (1/1)   | 100% (1/1)   |
| locality       | 75% (21/28)  | 100% (18/18) | 30% (3/10)   | 77% (10/13)  | 73% (11/15)  |
| maintenance    | 86% (6/7)    | 100% (2/2)   | 80% (4/5)    | 75% (3/4)    | 100% (3/3)   |
| move_in        | 100% (2/2)   | 100% (2/2)   | –            | 100% (1/1)   | 100% (1/1)   |
| name           | 100% (2/2)   | 100% (2/2)   | –            | 100% (1/1)   | 100% (1/1)   |
| owner_name     | 100% (2/2)   | 100% (2/2)   | –            | 100% (1/1)   | 100% (1/1)   |
| parking        | 100% (12/12) | 100% (6/6)   | 100% (6/6)   | 100% (4/4)   | 100% (8/8)   |
| phone_masked   | 100% (2/2)   | 100% (2/2)   | –            | 100% (1/1)   | 100% (1/1)   |
| price          | 100% (5/5)   | 100% (4/4)   | 100% (1/1)   | 100% (3/3)   | 100% (2/2)   |
| property_type  | 100% (3/3)   | 100% (3/3)   | –            | 100% (2/2)   | 100% (1/1)   |
| rent           | 88% (21/24)  | 100% (15/15) | 67% (6/9)    | 80% (8/10)   | 93% (13/14)  |
| tenant         | 79% (11/14)  | 100% (7/7)   | 57% (4/7)    | 86% (6/7)    | 71% (5/7)    |

## Dev failures (heldout details are hidden on purpose)

All dev fields correct.

## How to read this

- Held-out rows (10) were written by a teammate, kept secret from the coding agent, and added only after the parser was built. We did not change the parser after seeing them.
- Dev rows are 100% because the parser was built against them. The honest number is held-out: 74% field accuracy.
- Strong on held-out: BHK, floor, parking, facing, price, area (all 100%).
- Weakest on held-out: locality 30% (areas not yet in our locality list), tenant 57%, furnishing 60%, rent 67%.
- Wrong-but-green on held-out is 15%: fields shown green with a wrong value. Next fix: show low-confidence fields yellow instead of green ("flag, don't guess").
