---
name: portfolio-review
description: Reviews the user's Wealthfolio holdings against their written plan, from a redacted view with weights, gains and prices but no amounts. Flags drift, concentration, broken reasons, upcoming earnings and the tax cost of selling. Use when the user asks for a portfolio review, a weekly check of their holdings, or how their holdings compare with their plan.
compatibility: Needs uv, a read-only Wealthfolio MCP token in config.local.toml, and FINANCE_DIR or a start in the data directory. Works with a hosted model, such as Claude, because the script prints only the redacted view.
---

# Portfolio review

The script prints a redacted view of the user's Wealthfolio holdings. You compare it
with the user's plan and the news, and give analysis. The user decides, and turns a
decision in percent into share counts on their own machine.

## Privacy rules

These rules hold for every step:

- Of the user's data, read only two things: the output of the script below, and
  `$FINANCE_DIR/portfolio-plan.md`. You may read this skill's own files. Never open,
  read, list or `grep` another file in `$FINANCE_DIR`, such as `inbox/`, `out/`,
  `archive/`, `.pi-agent/` or `config.local.toml`.
- Never call Wealthfolio yourself: no MCP tool, `curl` or other request. Only the script
  talks to Wealthfolio, and it only reads.
- Never run the `token_command` from `config.local.toml`, and never read, print or store
  the token. If the command fails, ask the user to run it in their own terminal.
- Never ask for amounts, share counts, the portfolio value or account names, and never
  estimate them. If the user shares one, do not repeat it.
- Express each figure as a percent: weights, gains, drift and tax cost.
- A web search may name a ticker or a company. Never put weights, gains or the plan in a
  query.
- Change the plan only when the user asks, and never add an amount to it.
- Never save the view, the plan or the review to memory or to another file. Each review
  starts from a fresh `view`.

## Files

- `$FINANCE_DIR/portfolio-plan.md`: the user's plan. It holds target weights, a reason
  for each holding and sell rules, and no amounts. The user writes it.
- `$FINANCE_DIR/config.local.toml`: the `[portfolio_review]` table with the MCP URL and
  the token command. Only the script reads it.

A plan looks like this. The user may use another form:

```markdown
# Portfolio plan

Cash: 5% (2 to 10%). Any single stock: at most 15%.

## EXAMPLEA (XNAS)

- Target: 10% (8 to 12%)
- Reason: leads its market, and grows revenue more than 15% a year.
- Sell if: revenue growth stays under 10% for two quarters.
```

## Steps

Run the commands from the data directory, the one that holds `config.local.toml`.
`<skill>` is the path of this skill's directory.

1. On the first run, or after a connection error, test the setup:

   ```console
   uv run <skill>/scripts/portfolio_review.py check
   ```

   It lists each tool that the token reaches, with its input schema, and whether it
   writes. It fails when the token reaches a tool that writes. Show the result.

2. Get the view:

   ```console
   uv run <skill>/scripts/portfolio_review.py view
   ```

   Per holding it shows the ticker, the listing (a MIC, such as `XNAS`), the weight, the
   gain since purchase, the last price and the quote currency. Weights include cash, so
   the holdings and cash add up to 100%. Gains are unrealized, in the base currency, and
   include currency effects. Each `note:` line says what the figures leave out.

3. Read `$FINANCE_DIR/portfolio-plan.md`. If it does not exist, offer to help the user
   write one, from the example above. Do the review without it only if the user asks.

4. Search the web for news on each holding from the last month: results, guidance,
   management, regulation and big moves. Also find the next earnings date of each stock.
   Funds have none. Give the source and date of each fact.

5. Write the review:
   - **Drift**: each weight against its target and band. List holdings that are not in
     the plan, and plan entries that are not held. Include cash.
   - **Concentration**: weights over the plan's limits. Also name overlap the view does
     not show, such as two funds with the same top holdings, or one sector or country
     across several holdings. Say when this comes from your own knowledge.
   - **Reasons**: for each holding, say whether the news supports, weakens or breaks its
     reason, and whether a sell rule is met. Quote the plan's words.
   - **Earnings**: each earnings date in the next four weeks.
   - **Tax cost of selling**: Belka tax is 19% of a realized gain. Selling a holding
     with gain `g` costs `19% * g / (1 + g)` of the sale. For example, a +25% gain costs
     3.8% of what the sale brings. A sale at a loss costs no tax, and the loss can
     offset other capital gains. For carry-forward rules, refer the user to a tax
     adviser. The tax is computed in PLN, at exchange rates of the day before each
     trade. If the base currency is not PLN, say that the PLN gain can differ. The tax
     takes the oldest shares first, so a partial sale's gain can differ from `g`.
     Holdings in an IKE or IKZE pay no Belka tax on a sale. The view does not show
     accounts, so ask the user which holdings sit in one.

   End with the questions the user must answer, such as whether a reason still holds.
   Give options with their trade-offs, in percent: "reduce EXAMPLEA from 14% to 10%: at
   its +7% gain, the tax costs about 1.2% of the sale". Never give an order, such as
   "sell EXAMPLEA". Do not give share counts.

## When the script fails

- `The token reaches tools that write`: ask the user to create a token with only
  Holdings (read) and Accounts (read), and to set it in `[portfolio_review]`.
- `The token cannot use ...`: the token lacks the named scope. The user adds it in
  Wealthfolio.
- `No config`, or `needs [portfolio_review] ...`: help the user add the table from this
  skill's `config.example.toml`.
- `Set FINANCE_DIR`: run from the data directory, or ask the user to set the variable.
- `Token command failed` or `HTTP 401`: ask the user to check the token in their own
  terminal. Do not run the token command yourself.
