# Portfolio review

Reviews your Wealthfolio holdings against your written plan, for example once a week.
The agent sees a redacted view, with weights, gains and prices but no amounts. It flags
drift, concentration, broken reasons, upcoming earnings and the tax cost of selling. It
gives analysis, and you decide. You turn a decision in percent into share counts on your
machine.

The view never holds amounts, share counts, the total value, account names or account
numbers. Shares times price gives an amount, so it leaves out share counts. That is why
a hosted agent, such as Claude Code, may run this skill.

## Set up

These steps use the data directory from the
[Trade Republic skill](../trade-republic/README.md), `~/Data/Finance`. Create it if you
do not have it yet, outside the repository and outside cloud-synced folders.

1. Install the skill in the data directory, for Claude Code only:

   ```console
   $ cd ~/Data/Finance
   $ npx skills add pawelad/skills@<tag> --skill portfolio-review -a claude-code
   ```

2. Turn on Wealthfolio's MCP server, if it is not on yet. Set `WF_MCP_ENABLED=true` on
   the server, then restart it. Wealthfolio's own login must be on.

3. Create a read-only token. In Wealthfolio, open Settings > AI agent access > Personal
   access tokens > Create token. Give it only these scopes:

   | Scope           | Why                                 |
   | --------------- | ----------------------------------- |
   | Holdings (read) | Reads the holdings: `get_holdings`  |
   | Accounts (read) | Reads the cash: `get_cash_balances` |

   Do not reuse the import token. The script refuses a token that reaches a tool that
   writes. Pick an expiry, such as 90 days. Wealthfolio shows the token once.

4. Store the token in Proton Pass. Create a login item named `Wealthfolio MCP read-only`
   in the `Finance` vault, and paste the token into its password. Do not pass the token
   as a `pass-cli` argument: the shell history keeps it.

5. Add the `[portfolio_review]` table from `config.example.toml` to `config.local.toml`:

   ```console
   $ cat .claude/skills/portfolio-review/config.example.toml >> config.local.toml
   ```

   | Key             | Value                                                              |
   | --------------- | ------------------------------------------------------------------ |
   | `mcp_url`       | Your server's address with `/mcp`, over https                      |
   | `token_command` | A command that prints only the read-only token, as a list of words |

6. Keep Claude away from the other files. Save this as `.claude/settings.json` in the
   data directory:

   ```json
   {
     "permissions": {
       "deny": [
         "Read(./inbox/**)",
         "Read(./out/**)",
         "Read(./archive/**)",
         "Read(./.pi-agent/**)",
         "Read(./config.local.toml)",
         "Bash(pass-cli *)"
       ]
     }
   }
   ```

   The rules block Claude's file tools and shell commands such as `cat` and `sed` on
   those paths. They do not block a command that reads files without naming them, such
   as `grep -r`, or a script. The skill's rules forbid those reads.

7. Write your plan in `portfolio-plan.md` in the data directory. Give each holding a
   target weight, a reason and a sell rule, and add limits for cash and for a single
   holding. Do not add amounts: Claude reads this file. `SKILL.md` shows an example.

8. Check the setup in a terminal:

   ```console
   $ uv run .claude/skills/portfolio-review/scripts/portfolio_review.py check
   server: wealthfolio 3.13.1
   tools the token reaches:
     get_cash_balances: read-only
       ...
     get_holdings: read-only
       ...
   The token only reads, and reaches every tool the view needs.
   ```

   A tool that says `WRITES` means the token has too many scopes. Create a new one.

## Use

1. Run `claude` in the data directory.
2. Ask for a review, for example "Review my portfolio against my plan". Claude runs the
   view, reads the plan, searches the news and writes the review.
3. Decide in percent, for example "reduce EXAMPLEA to 10%". Turn the decision into share
   counts on your machine, in Pi or in Wealthfolio, then trade in your broker's app.

The view shows, per holding: ticker, listing (a MIC, such as `XNAS`), weight, gain since
purchase, last price and quote currency. For the portfolio, it shows the cash share and
the gain. Weights include cash. Gains are unrealized, in the base currency, with
currency effects. A `note:` line says what the figures leave out, such as a holding
without a price.
