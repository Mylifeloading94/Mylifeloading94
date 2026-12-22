# Running the forward trader 24/5 on a VPS

1. Rent the smallest Linux VPS (1 vCPU / 1 GB is plenty; any provider, Ubuntu 22.04+). Use a location near London for lower latency.
2. SSH in as root and run: `git clone -b claude/pensive-hawking-4t56hv <your repo url> /tmp/fb && bash /tmp/fb/deploy/install.sh <your repo url>`
3. Put your TradeLocker credentials in `/etc/forex-bot.env` (chmod 600; **change your TradeLocker password first**, the old one was typed in chat).
4. Test: run the paper command printed by the installer (sends nothing). Then `systemctl start forex-bot`.
5. Only ONE instance may run per account. Tell Claude when the VPS is live so the sandbox copy is stopped.

Safeguards are inside the program (2% risk, stop on every order, <=4 open, 2% daily stop, 15% drawdown kill-switch, no overnight, kill file).
Kill-switch / manual stop: `touch /opt/forex-bot/results_forward/KILL` or `systemctl stop forex-bot`.
Review weekly: `results_forward/journal.csv` (orders) and `spreads.csv` (real quoted spreads, for re-checking the cost model).
