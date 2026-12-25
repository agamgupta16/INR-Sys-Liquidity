# INR liquidity tracker

Shows where India's banking system liquidity stands, from RBI's daily "Money Market Operations" press release. Actual figures only. For education.
It runs without Claude and without your laptop: GitHub runs `update.py` each morning, and the `site` folder is the website.

## Set it up (once)
1. Upload everything in this folder to the repository, including the hidden `.github` folder.
2. Settings > Pages > Source: **GitHub Actions**.
3. Settings > Actions > General > Workflow permissions: **Read and write permissions**.
4. Actions > **Daily update** > **Run workflow**. When it finishes green, the page is at https://agamgupta16.github.io/INR-Sys-Liquidity/

GitHub Pages is free for a public repository and is not meant for paid or business sites. Move to other hosting before charging for this.

## After that
- It starts at 9:37 AM IST, with a second try at 10:17 AM. GitHub can start late.
- On weekends and holidays RBI often publishes nothing. The missing days are added when RBI releases them.
- Every new day must add up to RBI's own total before it is saved. If one does not, or RBI changes its page, the run fails, the last good figures stay, and GitHub notifies you.
- If runs are missed, the next one fills in the gap.
