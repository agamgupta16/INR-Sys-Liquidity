# INR liquidity tracker

Shows where India's banking system liquidity stands, from official RBI pages only: daily liquidity and operations, core liquidity, government cash, repos falling due, bond, T-bill and state loan auctions, OMOs, dollar swaps, buybacks, notes in circulation and liquidity announcements. Actual figures, except core liquidity and government cash between RBI's own dates, which are marked estimates. For education.
A second tab shows FPI flows into Indian shares and debt, day by day since January 2024, from NSDL's FPI Monitor. `update_fpi.py` reads it in the same morning run and saves `site/fpi.json`; each day must add up to NSDL's own totals first.
A third tab shows RBI's reserves every week and its net short forward book every month. `update_reserves.py` reads RBI's weekly supplement and reserves template in the same run and saves `site/reserves.json`. Nothing on it is estimated.
Another tab shows what banks and companies pay on certificates of deposit and commercial paper. `update_cdcp.py` reads CCIL F-TRAC's public reports, with CCIL's permission, and saves `site/cdcp.json`. Issuer types are in `cdcp_issuers.json`.
A fourth tab shows banks' credit-deposit ratio and funding since January 2021: deposits, loans, government bonds, certificates of deposit, and rates on new loans and deposits. All figures are RBI's. `update_banks.py` reads RBI's weekly report (tables 4, 5 and 10), the monthly release on lending and deposit rates and RBI's release calendar, and saves `site/banks.json`. It opens RBI's pages only when something new is due.
A fifth tab shows CPI inflation (base 2024): headline, food, core and other categories built from MoSPI's 358 item indices with its weights, what moved it, the real repo rate, and RBI's inflation projections with the date of the policy they come from. `update_cpi.py` reads MoSPI's open data service (api.mospi.gov.in) once a day at 4:30 PM from the 10th until the month's data is in (`cpi.yml`). `cpi_items.json` holds the weights and categories, `cpi_index.json` every index read so far. Do not delete them.

RBI's pages are read from its classic website, web.rbi.org.in. On 1 January 2027 RBI put a new website on www.rbi.org.in and the old addresses there stopped working. `rbi_site.py` holds the address for all the updaters, so it is the only file to change if RBI moves the pages again and keeps their layout.

It runs without Claude and without a laptop: GitHub runs `update.py`, `update_fpi.py`, `update_reserves.py`, `update_banks.py` and `update_cdcp.py`, `update_cpi.py` on the schedule below, and the `site` folder is the website.

## Set it up (once)
1. Upload everything in this folder to the repository, including the hidden `.github` folder.
2. Settings > Pages > Source: **GitHub Actions**.
3. Settings > Actions > General > Workflow permissions: **Read and write permissions**.
4. Actions > **Daily update** > **Run workflow**. When it finishes green, the page is at https://agamgupta16.github.io/INR-Sys-Liquidity/

GitHub Pages is free for a public repository and is not meant for paid or business sites. Move to other hosting before charging for this.

## After that
- It runs three times a day: set for 9:07 AM, 10:07 AM and 6:07 PM IST, and again at 8:07 PM on Fridays for RBI's weekly report. GitHub usually starts 40 to 60 minutes late.
- When RBI publishes a core liquidity figure (for the 15th or month-end, about two weeks later), it replaces the estimate and later days are worked out again. FERR is the average of banks' cash with RBI minus the CRR requirement over the day's own fortnight, worked out by the page. In a running fortnight it is the average so far from day 8, and the last fortnight's average on days 1 to 7. Core liquidity on the page = RBI-basis core in `data.json` - FERR; extra cash = banks' cash - CRR - FERR. Optical liquidity = RBI's net lending with a minus sign; FERR does not feed into it.
- Daily figures must add up to RBI's own total before they are saved. State loan and OMO results are checked against RBI's total where the page gives one. The last 15 days are re-read once a day to catch corrections.
- Bank figures are saved only if loans divided by deposits matches the ratio RBI prints, the parts add up to the totals, and the change fits the last saved figure. If one report cannot be read, the next one fills the gap. RBI's later corrections to old dates are taken from the reports one and two years after them.
- RBI sometimes refuses pages when asked too often. The updater then stops and the next run carries on.
- If a page cannot be read, the last good figures stay, the page says so, the item is retried on every run, and the run is marked failed so GitHub notifies you. RBI changing a page layout is the likeliest cause, and `update.py` then needs a fix.
- `state.json` remembers which releases were read. Do not delete it.
