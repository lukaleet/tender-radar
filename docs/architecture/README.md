# Reference architecture source

The source of the [reference architecture image](../reference-architecture.png). Change the diagram here, then render the image again; never edit the PNG by hand.

- `reference-architecture.html`: the diagram, one page of 2560 x 1508 pixels with absolute positions, inline styles and inline SVG arrows. It has no scripts.
- `icons/`: the 27 icons it uses, as SVG files.

## Render

```bash
scripts/render_architecture.sh
```

The script runs headless Chromium, or Chrome (set `CHROME` to the binary if neither is on `PATH`), and writes `docs/reference-architecture.png` at 2560 x 1508. The page loads DM Sans from Google Fonts, so render with network access; without it the text falls back to a system font and the layout shifts. Open the PNG and check it before you commit.

## Keep it in step

The diagram shows the design in [plan.md](../plan.md), and its numbered data flow is explained in [architecture-legend.md](../architecture-legend.md). When the design changes what the diagram shows, update the HTML, the legend and the footer date together, and commit the HTML and the PNG together.

## History

The diagram was drawn on a Claude canvas on 1 and 2 December 2026 and updated there after the verification spike. On 3 December 2026 its source and icons moved here and the canvas was retired (decision DR-40 in [decisions.md](../decisions.md)).

## Icons

The product icons and logos belong to their owners and are used only to label the products in the diagram. Apache Spark and the Spark logo are trademarks of the Apache Software Foundation. This is a personal project, not affiliated with or endorsed by Databricks or any other owner.
