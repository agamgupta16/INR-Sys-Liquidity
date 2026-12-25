# INR liquidity tracker

Shows where India's banking system liquidity stands, from official RBI pages only: daily liquidity and operations, core liquidity, government cash, repos falling due, bond, T-bill and state loan auctions, OMOs, dollar swaps, buybacks, notes in circulation and liquidity announcements. Actual figures only. For education.
A second tab shows FPI flows into Indian shares and debt (source: NSDL FPI Monitor; the primary and secondary split before November 2026 comes from FinBizNet, credited on the page). Its figures are in `site/fpi.json` and are not updated automatically.
It runs without Claude and without a laptop: GitHub runs `update.py` each morning, and the `site` folder is the website.

## Set it up (once)
1. Upload everything in this folder to the repository, including the hidden `.github` folder.
2. Settings > Pages > Source: **GitHub Actions**.
3. Settings > Actions > General > Workflow permissions: **Read and write permissions**.
4. Actions > **Daily update** > **Run workflow**. When it finishes green, the page is at https://agamgupta16.github.io/INR-Sys-Liquidity/

GitHub Pages is free for a public repository and is not meant for paid or business sites. Move to other hosting before charging for this.

## After that
- It starts at 9:37 AM IST, with a second try at 10:17 AM. GitHub can start late.
- Daily figures must add up to RBI's own total before they are saved. State loan and OMO results are checked against RBI's total where the page gives one. The last 15 days are re-read once a day to catch corrections.
- RBI sometimes refuses pages when asked too often. The updater then stops and the next run carries on.
- If a page cannot be read, the last good figures stay, the page says so, the item is retried on every run, and the run is marked failed so GitHub notifies you. RBI changing a page layout is the likeliest cause, and `update.py` then needs a fix.
- `state.json` remembers which releases were read. Do not delete it.
