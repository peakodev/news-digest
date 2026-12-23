---
status: Draft
owner: "Nazar"
reviewers: []
updated_at: "2026-12-24"
feature_size: "S"
---

# Test plan — digest-in-actions

## AC coverage

| AC (spec.md §5) | Test name (intent-based) | Level | Стан |
|---|---|---|---|
| AC-01 | an issue goes from candidates to main and Telegram | e2e | збір, запис і пуш перевірено на копії логу з підставним вибором; увесь ланцюжок після ввімкнення |
| AC-02 | a repeated send goes on where it stopped | integration | автотест |
| AC-03 | nothing is logged before the issue is recorded | e2e | випливає з будови: збір передає файли далі, а не комітить |
| AC-04 | the editor has only reading tools | e2e | перевірити під час проби |
| AC-05 | a trial changes nothing | e2e | перша проба |

## Edge cases / error paths

- повний випуск надсилають удруге → expected: нічого не надіслано (автотест)
- токена Telegram немає, потім він з'явився → expected: випуск надіслано повністю (автотест)
- у коміті змінено наявний файл логу → expected: пуш відхилено (перевірено вручну)
- Claude не повернув вибір → expected: крок падає з причиною, нічого не записано
