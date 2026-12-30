# Contributing to Civic Health ETL

You can start with a question, a correction, or an experiment. If you’re building something for your own use, feel free to keep developing it in your fork.

## Where to start

Use the [sample inputs](examples/sample_inputs/README.md) to explain a confusing field, flag an ambiguous match, or demonstrate a geographic edge case. Local knowledge is welcome. If you adapt the pipeline to another region, identify the assumptions that changed.

For small fixes, feel free to send a pull request directly. For a larger change, [open an issue](https://github.com/orgxdata/civic-health-etl/issues) if you’d like feedback before you invest time in it.

## Send a change

1. [Fork the repository](https://github.com/orgxdata/civic-health-etl/fork) and create a branch for your change.
2. Keep the change focused. If it changes behavior, add a small example or test that shows what should happen.
3. Check the result locally. For documentation edits, preview the Markdown and check the links or commands you changed.
4. [Open a pull request](https://github.com/orgxdata/civic-health-etl/compare) from your branch to `orgxdata/civic-health-etl` on `main`. Describe what changed, why it helps, and what you checked. Mention anything you couldn’t run.

## Local checks

Start at the repository root in Bash. Use the Python version listed in the [README](README.md).

```bash
python -m unittest discover -s tests -v
```

For packaging changes, run the [sample build](README.md#quick-start) and include the relevant counts from `QA_report.md`. Note any changes to source coverage, unresolved links, or review queues. A live data refresh is unnecessary for the offline tests.

## Report a problem

For ordinary bugs, include the smallest example that reproduces the problem, what you expected, and what happened. Include the operating system and Python version when relevant.

Use invented records for examples and tests. Keep patient data, private addresses, and identifiable case details out of issues and files. For mapping changes, show the source column, proposed destination, and how ambiguous cases reach review.

Keep sensitive security reports out of public issues and pull requests. Use GitHub’s private vulnerability reporting option if the repository has it enabled.

[Back to the README](README.md) · [MIT License](LICENSE)
