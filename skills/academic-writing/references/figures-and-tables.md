# Figures, Tables, Plots, and Visual Layout Guide

Synthesized from academic visual-design standards in machine learning, computer vision, and statistics—drawing in particular on **Zhuang Liu's Princeton Z-Lab *Figure & Table Guide* and *Writing Guide***, Edward Tufte's quantitative display principles, and `booktabs` typography.

---

## 1. The Self-Contained Skim Test (Core Principle)

A busy reviewer or reader should be able to grasp your core mechanism and primary empirical conclusions **solely by scanning the key figures, tables, and their captions**, without hunting through body paragraphs to decode axes or symbols.

- **Self-explanatory visuals**: Label axes, curves, panels, and comparison columns directly and unambiguously. If a reader must search page 4 to learn what `Setting B` or a dashed curve denotes, add that context directly to the legend, header, or caption.
- **Substantive captions on core displays**: Never put a half-line telegraphic caption (`\caption{Simulation results.}`) on a main figure or table. State:
  1. **What is shown** (task/setting, sample size $n$, replication count, error-bar or interval definition such as $\pm 1$ SE or 95% CI),
  2. **Visual cues** (line styles, markers, bolding convention, or shaded regions—described so they remain unambiguous in grayscale print), and
  3. **The primary takeaway** in one concise sentence for key teaser/summary displays.
- **Visual distinction between captions and body text**: Set captions one or two sizes smaller than body prose (`\captionsetup{font=footnotesize}` or `\captionsetup{font=small}`) so a reader scanning the page immediately separates captions from body paragraphs. Follow the target venue's required caption placement (below figures; below or above tables as mandated by the venue template).

---

## 2. Typography and Vector Format Discipline

Two mechanical mistakes account for the majority of amateur-looking figures in manuscripts: **wrong/tiny fonts** and **rasterized plots**.

1. **Vector PDF everywhere (`AW602`)**:
   - Export all plots, charts, and schematic diagrams as **vector `.pdf`**, never `.png` or `.jpg`. Vector PDFs stay razor-sharp at any zoom level and keep text selectable.
   - Trim outer whitespace tightly: in `matplotlib`, pass `bbox_inches="tight"`; for standalone PDFs, run `pdfcrop` (included in TeX Live).
   - **HTML/CSS diagram workflow**: When iterating diagrams programmatically in HTML/CSS, never screenshot to PNG and wrap in PDF (which creates a blurry raster PDF). Print directly to vector PDF via headless Chrome and crop:
     ```bash
     chrome --headless --print-to-pdf=out.pdf --no-pdf-header-footer diagram.html
     pdfcrop out.pdf fig_diagram.pdf
     ```
     Store the source `.py` or `.html` script alongside the `.pdf` in the repository for reproducible edits.
2. **Clean sans-serif fonts at caption-matched scale**:
   - Use **Arial or Helvetica** for text inside figures, plots, axis labels, legends, and flowcharts (avoid Times/serif text inside diagrams except for explicit mathematical symbols matching LaTeX notation).
   - **100%-zoom readability check**: Open the compiled paper PDF at 100% zoom. Every legend entry, tick number, axis title, and box label must be **roughly equal to or slightly larger than the caption font size**—never noticeably smaller.
   - **Avoid blanket bolding or ALL-CAPS in diagrams**: Bolding every label inside a flowchart reduces legibility and looks cluttered. Default to normal weight and sentence/title casing; bold at most one focal keyword if needed.

---

## 3. Diagrams, Teasers, and Algorithm Displays

1. **One simple diagram for the core idea**:
   - Resist multi-row, multi-column "rainbow pipeline" diagrams that annotate every minor tensor reshape. Capture the single conceptual leap in one clean schematic.
   - **Side-by-side structural contrast**: Place *Prior approach* vs. *Ours* side by side with parallel visual structure (or a concrete numeric micro-example) so the difference is obvious in three seconds.
   - **Compare multiple layouts early**: When generating diagrams via HTML/TikZ/Python, draft 3–4 parallel layout variants side by side before polishing one.
2. **Academic paper aesthetic (not web-UI aesthetic)**:
   - Default to **pure black (`#000000`)** text, thin pure-black box outlines, and thin, sharp, borderless pure-black arrows. Use gray *only* for secondary elements once pure black anchors the primary foreground (making gray the darkest color gives a washed-out webpage look).
   - Size boxes tightly around their text (avoid cavernous padding on all four sides) and keep arrows short enough to bridge boxes without awkward empty chasms.
   - When colored callout or prompt boxes span a page break (e.g., `tcolorbox` in an appendix), ensure every split fragment closes cleanly on all four sides (`breakable` with complete frame borders).
   - Replace noisy internal dividing lines with subtle colored background blocks where grouping is needed.
3. **Executable-style pseudocode when the method is simple**:
   - When the core algorithm reduces to 6–15 lines of clean Python/PyTorch/R-style matrix operations, a compact code or `algorithm` listing often communicates far more clearly than two paragraphs of prose.

---

## 4. Quantitative Plots (`matplotlib` / `ggplot2`)

- **Aspect ratio**: Make line plots and scatter plots slightly wider than tall (landscape rectangle). Avoid square or tall portrait frames unless facet geometry demands it.
- **Clean round Y-axis ticks**: Manually set axis ticks to clean round integers or decimals (`30, 50, 70` or `0.80, 0.90, 1.00`). Never leave auto-generated arbitrary decimal ticks (`30.3, 50.8, 71.3`).
- **Gridlines and bar geometry**: Add faint dashed background gridlines to line plots to aid value reading. Use sharp rectangular corners on bar charts (never rounded-corner bars).
- **Deliberate, grayscale-safe palettes**: Iterate on color harmony (e.g., deep indigo `#483e8c`, royal blue `#1b76d2`, warm coral `#dc8969`) and pair colors with distinct line styles (`solid`, `dashed`, `dotted`) and marker shapes (`o`, `s`, `^`) so curves remain distinguishable when printed in grayscale.
- **Show concrete samples and failure cases**: For generative, vision, or data-centric work, include actual data/output examples alongside summary metrics—and include honest **failure cases** (in main text or Appendix) to clarify boundary behavior and build reviewer trust.

---

## 5. Table Typography and Numerical Precision

1. **Zero vertical lines (`AW601`)**:
   - Remove all vertical rules (`|` and `\vline`) from `tabular` specifications. Use `booktabs` horizontal rules (`\toprule`, `\midrule`, `\bottomrule`, `\cmidrule(lr){...}`) or light row/block shading.
2. **Meaningful precision (`N.1`, `N.2`)**:
   - Report only digits supported by Monte Carlo or measurement precision (`81.2%` rather than `81.234%`; match decimal places uniformly within each metric column).
   - Keep numeral rendering consistent across the manuscript (either math-mode `$82.8$` or text-mode `82.8` according to house template, never mixed randomly in the same table or paragraph).

---

## 6. Page Layout, Placement, and Visual Rhythm

- **Full width for primary message figures**: Give flagship figures full width (`one row = one concept`). Do not squeeze a core conceptual figure next to an unrelated ablation just to save space. Minor ablations can share a two-column row.
- **Symmetric side-by-side subfigures**: Center the gap between side-by-side panels relative to the page margins (do not let wide left-axis labels shove both panels rightward), align visual centers of gravity (either both panels carry top titles or neither does), and align `(a)` / `(b)` subcaptions to similar line counts.
- **No narrow floating islands at page tops**: Avoid placing a narrow figure at the top of a page with vast white margins on both sides; use `wrapfigure` or mid-page placement instead.
- **Proximity and mandatory in-text reference (`AW604`, `AW605`)**:
  - Every figure and table **must** be referenced at least once in body text, and placed within roughly half a page of its first discussion (typically right below the paragraph introducing its experimental setup).
  - Never leave a section or appendix subsection containing *only* a table or figure with zero explanatory prose (`AW605`).
- **Visual pacing**: Interleave diagrams, tables, and plots across the manuscript so readers never hit three consecutive pages of unbroken text walls or five identical-looking tables in a row. In figure-heavy appendices (>5 pages), add a mini table of contents at the start of the Appendix and isolate layout cascades carefully without leaving half-empty pages.
