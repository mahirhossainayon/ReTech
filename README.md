# ReTech

Scan a laptop and estimate its new price and resale value in taka.

## Publish (free)
1. Create a public repository and upload everything here, including the `.github` folder.
2. Settings, Pages: deploy from branch `main`, `/ (root)`.
3. Actions, "Build Windows scanner", Run workflow. This creates the `.exe` download.

## Limits
Resale deductions for age, battery and condition are assumed rules, not learned from used-laptop sales. Prices come from Star Tech listings and go out of date. The `.exe` is unsigned, so Windows may show a warning. Photo damage detection is not built yet.
