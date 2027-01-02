# GridDuet

Edit and optimize a [PyPSA](https://pypsa.org) network together with an AI agent. You use the GUI, the agent uses MCP tools, and both work on the same network at the same time.

This is a prototype. It uses the `v2` branch of PyPSA, pinned to one commit.

![The overview of the results at one bus](docs/screenshot.png)

## Start

You need Python 3.12 or later, [uv](https://docs.astral.sh/uv/), Node.js 22 or later, and Linux. macOS should work too, but is not tested. The agent needs [Claude Code](https://code.claude.com/docs) or [Pi](https://pi.dev).

```bash
uv sync
npm --prefix frontend ci
npm --prefix frontend run build
uv run gridduet --workspace ~/my-networks
```

The browser opens with an example network of six German cities. The GUI can open and save `.nc` files inside the workspace folder only.

| Option | Meaning |
| --- | --- |
| `file` | Network to open, relative to the workspace |
| `--workspace` | Folder for network files, by default the current one |
| `--port` | Port, by default 8765; 0 picks a free one |
| `--any-port` | Pick a free port if this one is used; the desktop app uses it |
| `--terminal` | Command that the terminal runs |
| `--claude` | Claude Code for the chat, by default `claude`; for example `'claude --model sonnet'` |
| `--pi` | Pi for the chat, by default `pi` |
| `--no-browser` | Do not open the browser |
| `--stop-with-stdin` | Stop when the standard input closes; the desktop app uses it |

## Desktop app

The app is one installer with its own Python, so its users need neither Python nor Node.js. It opens and saves networks in `Documents/PyPSA`, or in `~/PyPSA` if there is no documents folder. To use another folder, pass it when you start the app: `gridduet <folder>`. To use the agent, install Claude Code separately.

Build it on the system you want it for. You also need [Rust and the Tauri system packages](https://v2.tauri.app/start/prerequisites/).

```bash
npm --prefix desktop ci
npm --prefix desktop run build
```

The installer is in `desktop/src-tauri/target/release/bundle`. On Linux it is about 190 MB, and about 850 MB once installed. On macOS it is about 150 MB and 700 MB.

| System | State |
| --- | --- |
| Linux | Works, as a `.deb` package |
| macOS 15 or newer, Apple silicon | Works, as a `.dmg`. Apple has not checked it yet, so macOS blocks it at first. Allow it under *System Settings > Privacy & Security* |
| Windows | Does not work, because the terminal needs a Unix system |

The workflow *Desktop app* on GitHub builds both packages, installs them and starts the app. It runs for changes to `desktop/` or the dependencies. When you start it by hand, you can download the installers from its page.

To sign the macOS app, add these secrets to the repository: `APPLE_CERTIFICATE` (a *Developer ID Application* certificate as `.p12`, in base64), `APPLE_CERTIFICATE_PASSWORD`, `APPLE_ID`, `APPLE_PASSWORD` (an app-specific password) and `APPLE_TEAM_ID`. Then start the workflow by hand. It signs the app and has Apple check it. Everyone who can push to the repository can use these secrets.

## Start with a preset

**New** lists published networks beside the empty one. **Open** downloads one the first time, and the bar at the top shows how far it is. You can go on working meanwhile. If you have changed your network by then, the preset waits under *Cases*, and otherwise it is shown.

| Presets | Download | |
| --- | --- | --- |
| European bidding zones, British Isles grid | 3 to 8 MB | Power systems for some days, quick to optimize |
| [PyPSA-Eur](https://github.com/PyPSA/pypsa-eur), electricity | 4 MB | Europe in 37 regions for a year, with new capacities to find |
| PyPSA-Eur, all sectors | 10 MB | Europe in 50 regions. Only 24 moments, for a first look |
| [Open-TYNDP](https://github.com/open-energy-transition/open-tyndp), 2030 and 2040 | 400 MB | Power and hydrogen, hourly for a year |
| [PyPSA-DE](https://github.com/PyPSA/pypsa-de), 2030 and 2045 | 690 MB | Germany with all sectors, for a year |
| [Carbon management in Europe](https://doi.org/10.1038/s41560-025-01752-6) | 670 to 720 MB each | With and without H2 and CO2 networks, for a year. A version with three weeks has 38 MB |
| Constant power from wind and sun, three futures, Nigeria and Benin | below 1 MB | Small ones to try things out |

- Those from 400 MB on come with their results. Each needs about 2.5 GB of memory, and they are too large to optimize on most computers.
- To compare the scenarios of the carbon management paper, open several and hold Ctrl or ⌘ in *Cases*.
- Or ask the agent: *Open PyPSA-DE for 2045 and explain what sets the power price*.
- A preset has no file in your folder until you press **Save as**. The downloads are in `~/.cache/gridduet/networks`, and the bin beside a preset deletes its download.

**Source** leads to the authors of each one. If you publish something with it, cite them.

## Fill a network with published data

*Prepare*, *Data* fills a network that has buses. Or ask the agent: *Add the German power plants of 2025 and the demand of 2019, with costs for 2030*.

| Data | Download | What you get |
| --- | --- | --- |
| Demand of European countries (ENTSO-E) | 29 MB | Hourly demand of 2015 to 2025, shared among the loads or buses of a country |
| Power plants of [powerplantmatching](https://github.com/PyPSA/powerplantmatching) | 40 MB | The plants that run in a year, as one generator or store per technology at the nearest bus of their country |
| [Technology data](https://github.com/PyPSA/technology-data) of PyPSA, 2020 to 2050 | 2 MB | Investment, fixed and variable costs, efficiencies and emissions |

- **Look at it** shows the rows of a dataset before you use it. **Source** leads to its authors, and its licence is beside that.
- The network keeps a **recipe**: what was added, with which options, from which version of which data. It is saved in the file, and a report lists the sources under *Setup*. You need the data only to run a recipe, not to open the network.
- **Run it again** with another year or country, and the new components replace those of the last time. This also replaces what you have changed in them since. New plants get the costs of the recipe, and your own components keep theirs. Undo brings everything back.
- PyPSA wants investment and fixed costs for the time that the snapshots stand for, not for a year. So on a network with one day, they are a 365th. Set the costs again if you change the snapshots or their weights. If you optimize only some of the snapshots, the investment is still that for all of them.
- **Remove** deletes what a part has created. Values that it has changed in your own components stay.
- Say to which country a bus belongs with a column or a group, or name the one country of all buses.
- A demand comes from the same date and hour (UTC) of its year, so weekends can be at other dates. If scenarios have different loads, they keep their differences. Gaps of up to three hours are filled. With longer ones, nothing is added and a message names the years that are complete.
- Wind and sun need a profile, which the data does not have. The form suggests a generator of your network that has a fitting one. Without a profile, they are left out, and a note says how much.

The downloads are in `~/.cache/gridduet/data`, and the bin beside a dataset deletes them. Everything works offline after that.

## Edit a network

- **Draw a line**: choose *Components* in the panel on the left, press **+** beside it, choose *Line* and click two buses, on the map or in the schematic. Or drag from the dot below a bus to another bus. Links and other branches work the same way. A new bus goes where you click on the map.
- **Click what is at a bus on the map**: rest the pointer on the bus or on the symbols beside it. A list opens with all buses at this place and everything attached to them. Click a line to select it, or hold Ctrl or ⌘ to select several. Where the symbols do not fit, a mark such as *+3* says how many there are.
- **Edit a component**: right-click it, on the map, in the schematic or in the panel on the left, and choose **Edit**. That opens its row in the table. The menu also explains its results, selects what is like it and deletes it. For what is selected already, the pencil and **…** beside its name below the drawing do the same.
- The tab **Components** in *Prepare* edits all components of a type in a table, like a spreadsheet: a click chooses a cell and typing replaces what is there, while a double-click or F2 puts the cursor into the text. You can paste a block of cells. A value that is refused stays in red, to correct it, and Esc brings the old one back. The bar above it changes many components at once, for example to multiply all loads by 1.1: those you have selected, or else all that the filter shows. With scenarios, it says in which of them.
- **Like another one**: a new component can take the carrier, the costs and the profile of one that is there already. Choose it at *like*. A wind or solar plant without a profile could run at full power at night, so GridDuet offers the profile of a similar one, and says so if there is none.
- **∿** in a cell of the table, or Alt+Enter, opens a time series, with a chart. Paste values, or import a CSV file. In the table, one CSV file can set the series of many components: one column for each, with its name in the first row.
- **Select many**: hold Ctrl or ⌘ and click, in the panel on the left, in the network or in a row of the table. This mixes groups, composites and components, and means everything in any of them. The same click takes an item out again, and so does its × in the menu of the selection. Esc or a click on an empty spot clears the selection (a click on an area of the map selects that), and so does a second click on the only item that is selected in the panel on the left. In the table, the narrow column on the left selects rows, with Shift for a range. Or hold Shift and draw a box on the map or in the schematic to select its buses. In its menu, a selection can grow to the same carrier, the same bus or the whole type. The selection has an outline, and what is not selected fades.
- **Energy carriers**: a network with many sectors is easier to read one at a time. Select an energy carrier on the left, and the map shows its network in its own colour, with the rest faint behind it. A click still finds the faint buses, and a box selects only those that stand out. What makes or uses it is beside its buses. In a network with more than three energy carriers, a component also brings the network of its carrier to the front. The list above the drawing chooses which energy carriers the map, the schematic and the overview draw, with what is at them and the links between them. The numbers stay those of the whole network. Or ask the agent: *Draw only hydrogen and electricity*.
- **Shapes**: the map can draw areas such as countries or bidding zones, also from a GeoJSON file or around the buses. See [Areas on the map](#areas-on-the-map).
- **Undo** and **Redo** work for your changes and for those of the agent. Press Ctrl+Z and Ctrl+Shift+Z. A message says what was undone. While the report is open, Ctrl+Z undoes in the report.

The sliders beside **Optimize** open the [settings of the optimization](#set-up-the-optimization). **Solver** shows its log while it runs, and **Cancel** stops it. You can start the optimization of another network meanwhile, which waits for its turn.

## Keyboard

Press **Ctrl+K** for the command palette, a small window that finds all commands and components as you type. Enter runs a command. For a component, it selects it and zooms to it, and Ctrl+Enter adds it to the selection. On a Mac, use ⌘ instead of Ctrl.

| Keys | |
| --- | --- |
| F1 | Help, with all keys |
| Ctrl+K, Ctrl+P or Ctrl+Shift+P | Command palette |
| Ctrl+1 to Ctrl+6 | *Prepare*: Overview, Statistics, Components, Composites, Time, Optimization |
| Ctrl+7, Ctrl+8 | *Analyze*: Overview, Statistics |
| Ctrl+9 | *Report* |
| Ctrl+F | Groups and components. The arrows move in the lists, → opens a line and ← folds it. Enter selects, and Ctrl+Enter adds to the selection |
| Ctrl+E | Edit the selection in the table |
| Ctrl+I | Agent |
| Ctrl+B | Open or fold the panel on the left |
| Ctrl+Shift+B | Open or fold the agent on the right |
| Enter, Delete | In the schematic: select or delete what has the cursor (Tab moves it) |
| Ctrl+J | Open or fold the panel at the bottom |
| F | Zoom to the selection, or to the whole network |
| Ctrl+Shift+Enter | Optimize |
| Ctrl+O, Ctrl+S, Ctrl+Shift+S | Open, Save, Save as |
| Ctrl+Z, Ctrl+Shift+Z | Undo, Redo. In the report, Ctrl+Z undoes there |

*Data* under *Prepare* has no key of its own. The terminal keeps its own keys. On Linux, leave it with Ctrl+Shift+P. In the browser, these keys replace those of the browser, for example to go to another tab.

## Light or dark

The page follows your system at first. The button beside **Help** makes it light or dark, or lets it follow the system again. Your choice stays in this browser. Or ask the agent: *Make it dark*. A report that you save or print is always light.

## Groups and composites

The panel on the left has the cases at the top, and below them either the **Groups** or the **Components**. A line opens to show what is in it, and **+** adds something. The field above the lists looks in both. A dot at the other list says that something in it is selected. Drag the right edge of the panel to make it wider, and double-click it for the usual width. **«** folds the panel to a narrow strip, for more room. The agent on the right folds the same way, and goes on working. In a narrow window, both start folded. Or ask the agent: *Fold the panel on the left*.

**Groups** divide the network. Click a label to select all that belongs to it, or hold Ctrl or ⌘ to add it to the selection or take it out. The arrow beside it opens the next level, and the pencil edits it.

- **Energy carrier** is what the buses carry, such as electricity or hydrogen. It opens to its buses, and a bus to what is attached to it. A link between two energy carriers is in both. If the buses have a `unit`, it stands beside the name.
- **Technology** is the carrier of all else, such as wind or gas. PyPSA keeps both in one table of carriers. Loads and lines that only repeat the carrier of their bus are not listed as a technology.
- **Composite type** is a kind of technology with several components, such as a hydrogen storage. It opens to its composites. A click selects all of them, and the results count each as one element.
- **Your own groups**, such as countries or operators, have any labels and columns you like. If your buses have a column such as `country` already, one click makes it a group. To put components into a label, select them and press the folder beside it. This also combines energy carriers, such as all kinds of heat: select them with Ctrl or ⌘ first, and all of their buses get the label. Technologies combine in the same way. Or ask the agent: *Group the energy carriers into heat, power and fuels*. The results stay up to date and can be grouped by it at once, unless a custom constraint or a composite type uses groups. What is at a bus belongs to the label of its bus, unless it has one of its own, and a line belongs to a label if both of its ends do. A group can be inside another one: give the countries a column `bidding_zone`, and each zone opens to its countries.

**Components** are what you pick one by one, buses included, along with the composites made of them. Here a click on a bus selects the bus only, while in *Groups* it selects all that is attached, too. A **composite** is a technology of several components with the constraints that tie them, such as a battery whose charger and discharger share one inverter. Define a type once, in YAML and starting from an example, and then add as many as you need. A click on one selects all of its parts, and **Edit** opens its parameters. PyPSA needs it complete, so deleting a part deletes all of it.

The map and the schematic draw each composite as **one element**: at its bus if it has only one, and else between its buses. What is connected to a bus inside of it stays visible. Double-click it to see its parts, in the schematic with a frame around them, or choose *Show its parts* in its menu. The button above the drawing opens or folds all of them. Or ask the agent: *Show me the parts of the storage in Hamburg*. To connect something to a bus inside, open the composite first.

Results treat a composite in the same way. **Overview** and **Statistics** count only what a selected composite gives to the network and takes from it, not what goes round inside. If you connect something else to a bus inside, each part at that bus counts: the balance is still what leaves the composite, but supply and withdrawal include what its parts pass on to each other there. The drawing says how much that is at each bus, and *Statistics* can compare composites, or their types, by energy and money. If you select several composites and nothing else, or a *Composite type* with several, it does so by itself. **Filter** can keep one type. Cost and capacity are those of all parts. If you select only some of its parts, or a *Technology*, you see the results of those parts.

The tab **Composites** in *Prepare* compares them. For each type, it draws how the parts are connected, lists the constraints that tie them, and has a table of its composites with their parameters. The example network has one: a hydrogen storage in Hamburg, made of an electrolyser, a tank and a fuel cell.

Groups and composites are those of PyPSA, [`n.groups`](https://github.com/PyPSA/PyPSA/blob/v2/docs/api/components/groups.md) and [`n.composites`](https://github.com/PyPSA/PyPSA/blob/v2/docs/user-guide/optimization/composites.md), and are saved with the network.

## Set up the optimization

The tab **Time** in *Prepare* decides what the optimization sees of the time series. The network keeps all of its snapshots:

| | |
| --- | --- |
| **First and last snapshot** | Optimize only a part of the time, for example one week to try something. The results then show only this part. With investment periods, it counts in each, as they repeat the same hours |
| **Group hours** | Optimize a large network with fewer snapshots, see [below](#large-networks-on-a-usual-computer) |

Below them, charts show demand, wind and sun, before and after the hours are grouped. So you see what grouping loses before you optimize. Of a longer time, they show the time around the highest demand, usually a week, and the lowest and highest values of all of it. Wind and sun are the mean of all profiles.

The tab **Optimization** has all else that decides what PyPSA optimizes and how: the settings, your own constraints and the formulation.

**What to optimize** has the arguments of [`n.optimize`](https://github.com/PyPSA/PyPSA/blob/v2/pypsa/optimization/optimize.py). They are saved with the network, undo takes them back, and they count for your runs and for those of the agent. So two open networks can differ in them, and a comparison of both says so.

| | |
| --- | --- |
| **Rolling horizon** | Optimize the dispatch in windows, one after the other |
| **Transmission losses** | Lines and transformers with a resistance lose energy. *Secants* add segments until a tolerance is met, *tangents* use a fixed number |
| **Let units be partly on** | Units with unit commitment need not be on or off as a whole. This is faster, and the results have prices |
| **More arguments** | The cost of existing capacity in the objective, the big-M, the scale of the objective, the cycle basis, all shadow prices in the file, and the check of the inputs |

**Solver** has the solver, its method, a time limit and more. This stays in your browser and is the same for all networks. The agent chooses its own solver for its runs, and can change yours if you ask it to.

Or ask the agent: *Optimize only the first week, with losses in the lines*.

### Large networks on a usual computer

A year with all its hours often needs more memory than a computer has. Two settings help, alone or together:

- **Group hours**, in the tab *Time*, takes neighbouring snapshots together. *Blocks* all have the same length, such as 3 hours. *Segments* have any length: short where demand and weather change fast, and long where little happens. The results have one value for each group, and its hours count.
- **Rolling horizon**, in *Optimization*, optimizes one window after the other, such as 168 snapshots, and each goes on from where the last one has ended. So it needs the memory of one window only. With an *Overlap*, a window also sees the start of the next one.

A window cannot choose capacities, because it does not know the rest of the year. So let a workflow do that first: **Large network**, in *Workflow*, chooses the capacities with grouped hours, keeps them, and then finds the dispatch in every snapshot window by window.

Take enough segments for the capacities, about one for each 6 hours. They average what is in them, and with too few, nights and calm hours vanish. In a test with six weeks of PyPSA-Eur, 3-hourly with 37 regions, capacities from segments of 6 hours left 0.2 % of the demand unmet, and those from 12 hours 1.6 %. Fewer segments are good for a first look.

Even so, capacities from grouped hours can be too small for a single hour, and then the dispatch has no solution. So the workflow offers to **allow unmet demand** for 10,000 per MWh. This adds a generator at each bus with a load, as large as the highest demand there. The results then show when and where demand stays unmet.

A window also does not know what storage and a CO2 limit are needed for later. So GridDuet first makes a plan for the whole time, with few snapshots. It says how full each storage should be at the end of each window, and how much of a limit each one should use. A window departs from it only if that saves more than three times the highest price of the plan. The result is usually a little dearer than all at once, and the limit holds for the whole time. If storage that should end as it started cannot do so, the run says how much is missing.

Or ask the agent: *This network is too large for my computer. Optimize it in steps*.

### Sensitivity to one value

How do cost and capacities change with a tighter CO2 limit, or with cheaper solar? **Sensitivity**, below *Settings* in the tab, optimizes the network several times and changes one value each time:

- **Choose the value**: a limit, or a number of any components, such as the capital cost of all solar. It can be set to each value, multiplied by it or raised by it. *From*, *To* and *Runs* fill in the values. Leave out those that you do not need, or add your own.
- **Your network stays as it is.** The runs go one after the other, with the same settings and solver as **Optimize**. If one has no solution, the others go on, and the table says why it failed.
- **Compare the runs**: the table has the cost, the mean price and more for each run. *Cases*, at the top left, lists the runs below their network. A click shows one in all views, and Ctrl or ⌘ compares several. *Statistics* then also has the chart **Over** the value.
- **Go on with a run**: the button beside the list in *Cases* opens the shown run as a network of its own, to edit or save it.

**Save** keeps the runs in the file of the network, and they are there again when you open it. The next sensitivity or workflow of this network replaces them. See [what is in the file](#runs-in-the-file). Or ask the agent: *How do the costs change if the CO2 limit falls to zero?*

### A workflow of several stages

Often one optimization is not enough: first choose the capacities, then test them with a higher demand, and then check the power flow. **Workflow**, below *Sensitivity* in the tab, does that in one go. It is a prototype, because PyPSA has no workflows yet, see [below](#workflows).

- **Start from a usual one**, such as *Expansion, dispatch and power flow*, and change its stages. Each stage is an optimization or a power flow.
- **What a stage takes over**: it starts with the inputs of the stage before it, or of another earlier one. It can keep the capacities that this one has chosen, take them as a minimum or choose them again. A power flow takes over the dispatch.
- **What is different in it**: **Change an input** multiplies or sets a value, such as the demand of all loads. The stages that start from it have the change, too, but choose their capacities anew unless they keep them. A stage can also optimize only some of the snapshots, for example the capacities for two weeks and the dispatch for the whole year.
- **Your network stays as it is.** If a stage has no solution, those that build on it do not run, and the table says so. Only a first stage without changes does the same as **Optimize**, so its results are also those of the network.
- **Compare the stages** in the table, or as cases like the runs of a sensitivity.

The file keeps the stages and [their results](#runs-in-the-file). **Edit as YAML** shows all of them as text, with what the page has no field for: custom constraints for one stage, series as inputs, and capacities of one type only. **Undo** on the page takes back the last change there. Or ask the agent: *Would the grid still hold if we built these capacities and the demand grew by 10 %?*

### Runs in the file

**Save** writes the runs of the last sensitivity or workflow into the file of the network, also if the network has changed since. PyPSA opens such a file as usual and sees only the network.

What the runs have in common, such as the time series of the inputs, is in the file only once. But each run adds its results: next to nothing in a small network, and about as much as the network with its results in a large one. To leave them out, clear the box in **Save as**. **Save** then does so too, until you open the network again. Or ask the agent: *Save it without the runs*.

A file saved while the runs still go on has those that are complete.

### Custom constraints

Below the settings, the tab adds constraints to the optimization, and changes what PyPSA optimizes by itself.

- **Limits** has the limits that PyPSA knows by itself (`GlobalConstraint`). Its **+** starts one for CO2, and so does *Add CO2 limit* in the command palette. You give one number in tonnes, and what each fuel emits, which is `co2_emissions` of its carrier. It can fill in typical values, but not where the network brings CO2 to a store, as PyPSA-Eur does: there the limit counts what is added to the store. Fuels that bring all their CO2 there would count twice, so the form leaves them out. Below each limit stands how many components it covers, and after a run how much of it was used.
- **What has no effect** is marked: a limit that covers nothing, a carrier or a component that does not exist, a wind farm without a profile, or a bus that needs more than can reach it. The list above the settings has all of them, and after a run, the message at the bottom names the limits without effect. The agent sees the same.
- **Not saved yet**: what you type stays, also when you load the page again. **Optimize** and **Save** ask what to do with it.
- **Start with an example**, such as a limit for the energy of a carrier or a minimum share, and change its names and numbers. Or ask the agent: *Lignite may produce at most 20 GWh*.
- PyPSA checks the names and dimensions when you save. If something is misspelled, it says what you may have meant.
- **A number for each component**: a constraint can read its own parameter, such as an energy budget. A list below the definition then has a field for each component. With `missing: absent`, the constraint leaves out those without a value.
- **Formulation** lists all that PyPSA optimizes, to look up names. *Switch off* removes a constraint of PyPSA, and *Change* starts with what it says now. The objective can be changed, too.

These are the overrides of PyPSA, [`n.optimize.overrides`](https://github.com/PyPSA/PyPSA/blob/v2/docs/user-guide/optimization/custom-constraints.md#overriding-the-formulation), and are saved with the network. They are YAML and no Python, so nothing in them can run a program or read a file. That is why the agent may write them as well, with the same preview as any other change.

## Look at the inputs

The tab **Overview** in *Prepare* has key numbers below the drawing: how many components there are, what is installed, the demand and its peak, and the capacities and costs of each technology. Like the overview of the results, it follows the selection. Click a type of component to see all of it in the tab *Components*, or a technology to select it. Components that are not active, or not built yet in the shown period, count in the numbers of components but have no capacity. The demand is what loads take, as in the results, while *Statistics* subtracts what loads give. The agent reads the same numbers with `get_statistics` and the source `inputs`.

The tab **Statistics** in *Prepare* draws the inputs with the same charts as the results, see [Explore the results](#explore-the-results). It needs no optimization, and follows each edit.

| | |
| --- | --- |
| **Energy** | Demand, and the energy that the generators could give at most |
| **Capacity** | Installed capacity and storage, the limit of the expansion, and the availability, for example of wind and sun |
| **Money** | Marginal cost, investment cost for 1 MW, and the cost of what is installed |

*Over time*, *Duration* and *Day pattern* work for the demand, the available energy, the availability and the marginal cost. With investment periods, it shows what exists in the period that you choose under *Cases*.

## Areas on the map

A network can have areas in [`n.shapes`](https://github.com/PyPSA/PyPSA/blob/v2/docs/user-guide/components/shapes.md), such as countries, bidding zones or the sea around them. The map draws them below the network. **Shapes**, above the map, chooses the layers and their colours:

- **One for each layer** or **one for each shape**, where neighbours differ.
- **A number**: the demand, what is installed or another statistic of the inputs, and in *Analyze* also those of the results, such as the price or the curtailment. At a chosen moment, the price is the one of that moment.

Click an area to select what it stands for. Or ask the agent: *Colour the bidding zones by price*.

### Add areas

Press **Shapes** above the map, then **Import …**, and choose a GeoJSON file. A dialog asks for:

- **Layer**: the name to draw them under. If the network has this layer, the file replaces it.
- **Name of each shape**: the property of the file that has it.
- **Each stands for**: the bus with this name, or all buses with this name in a column, such as `country`. If the network does not know the names, choose **The buses inside it**. Each bus then gets the name of its shape in a column, so you can also group by it. Buses in no shape keep what they had.

GridDuet looks which names the network has, and suggests what fits. The bin beside a layer deletes it. Undo takes back both. The results stay up to date, unless you change a column that is there already and the network has custom constraints.

Or put the file into the workspace folder and ask the agent: *Import zones.geojson and colour the zones by demand*. It cannot see files elsewhere on your computer.

The coordinates must be in degrees, as GeoJSON has them. If the file names another system by its EPSG number, they are converted. Other formats, such as shapefiles, need to be converted to GeoJSON first.

### Create areas around the buses

Without a file, press **Shapes** above the map, then **Around the buses …**. Each point then belongs to the nearest bus. A dialog asks for:

- **One area for**: each bus, or all buses with the same name in a column, such as `country`.
- **Energy carrier**: buses of several carriers often share a place, which only one can have. Usually it is the carrier at the most places. For a column, all buses count. Buses inside composites get no area.
- **Border**: where the areas end, such as a layer of countries or offshore regions. Each of its shapes is divided between its own buses, so no area crosses a border. If the layer stands for nothing, a shape without a bus goes to the nearest ones. Without a layer, the areas end a little beyond the outer buses.

Or ask the agent: *Divide the countries between their buses*.

### Routes of lines and links

The map draws a line or link straight from bus to bus, unless the network has its route. Import a GeoJSON file with lines the same way, and choose **The line of this name** or **The link of this name** for **Each stands for**. The map then draws it along its route, and its colours, arrow and clicks stay as they are. A route can have several parts. Of two circuits in one shape, the map draws the shorter. Names that are only numbers are suggested only if the property is called `name`, `line` or `link`, but you can choose them. Untick its layer under **Shapes** to get straight lines again. A route of a line that the network does not have is not drawn, and a composite that is folded has straight lines. Such a shape has the type `Line` or `Link` as its `component`, and the name in `idx`.

### What an area stands for

PyPSA leaves open what the columns of `n.shapes` mean. GridDuet reads them like this:

| Column | Meaning | Examples |
| --- | --- | --- |
| `component` | What `idx` is a name of: a component type, or a column or group of the buses | `Bus`, `Line`, `country` |
| `idx` | The name of the component, or a label in that column. The area then stands for all buses with this label | `DE0 1`, `DE` |
| `type` | The layer | `onshore`, `offshore`, `bidding zone` |

```python
n.add(
    "Shape",
    zones.index,
    geometry=zones.geometry,
    component="Bus",
    idx=zones.index,
    type="bidding zone",
)
```

Networks of PyPSA-Eur work as they are. Their countries have no `component`. Then `type` can name the column, or else GridDuet looks where the names in `idx` occur. An area that stands for nothing is drawn, but has no number and cannot be clicked. One without a value, such as a zone without demand, has no colour. If you rename a bus or a label, its areas follow.

If the drawn layers stand for different things, such as zones and countries, only the one with the most areas has the colours, and the others have borders. The zones of the example are made up.

## Compare networks

Several networks can be open at once. *Cases*, at the top left, lists them. **New** and **Open** add one, and the untouched example makes room for the first. Click a network to show it: the drawings, the tables, your edits and **Optimize** are about this one. Each network keeps its undo steps, its results and what the agent proposes there. An optimization goes on while you look at another network, but only one runs at a time.

The plus of *Cases* makes another network of the shown one:

- **Duplicate this network** copies it with its results. Then change the copy, for example without its coal plants, and optimize it.
- **Keep these results** keeps the inputs and results of the last run, to compare the next ones with them. After the next run, **Keep that run as a case**, below the numbers of the *Overview*, does the same for the run before. Each open network holds the results of its last two runs in memory.

To compare, hold Ctrl or ⌘ and click more networks, or choose **Compare all**. *Statistics* then has a bar, a line or a chart for each of them, see [Compare the cases](#compare-the-cases). Point at a network to rename or close it. Closing leaves its file alone, and asks you first if you would lose something.

## Plan for several futures or years

The layers button of *Cases*, at the top left, opens *Scenarios and periods*:

- **Scenarios** are possible futures with a probability, such as a calm and a windy year. The optimization finds the capacities that are best on average.
- **Investment periods** plan several years at once. Give components a `build_year` and a `lifetime` to say when they exist. A CSV file with time series can have the rows of one period, which all get, or a column `period` before the times.

*Cases* then chooses the scenario and the period that everything shows. It also says if your edits change all scenarios or only this one.

### Compare the cases

To compare, hold Ctrl or ⌘ and click more networks, scenarios or periods, or choose **Compare all**. *Statistics* then shows each combination as a case of its own: side by side in bars and tables, and on the same scale over time. The first scenario or period is the reference. For networks, **Compared with** in *Cases* chooses it: by itself it is the network that the shown one is a copy of, or an earlier run of it that you kept. **Compare** in *Statistics* shows how much the others differ from it, and **By** can also group by network, scenario or period.

Cases are never added up without saying so. *Expected* is the mean of all scenarios, weighted by their probability. *All* is the sum over all periods: energy times their years, and money with their weights in the objective. So costs add up like in the objective of the optimization. Capacities have no sum over the periods, and those that the optimization chose are the same in all scenarios. The map, the day pattern and all other views show the first case.

Networks are compared by name:

- The scenarios and periods that you choose apply to each network that has them. A network without any stands for itself, beside each scenario or year of the others.
- If you select a group, such as a technology, each network brings its own members. Single components need the same name in both.
- Your own groups need to be only in the shown network. The others use them, too, if they have none of that name, and the statistics say so. If all of a technology or of an energy carrier has the same label, as in a group of renewable and fossil plants, it counts by technology or energy carrier. Otherwise, as for countries, buses and components need the same names. What has no label of its own has that of its bus.
- A line above the chart says if a network has no results yet, lacks a scenario or a period, or covers another number of hours. Networks with different snapshots have no chart over time, but **Duration** works.

## Explore the results

The main area has three parts. **Prepare** is what goes into the optimization: an overview with the network as a map or a schematic (the schematic comes first if no bus has coordinates in degrees), the components in a table, the composites, the time axis, the setup of the optimization and statistics of the inputs. **Analyze** is what comes out. A dot appears there when a run is done, and it says *outdated* (in a smaller window, it shows a ring) once you change the network. **Show the results** beside *Optimize* leads there. If a run fails, *Analyze* says what may be the cause. **Report** is for what you tell others about it, see [Write a report](#write-a-report).

- **Overview** draws the network with its flows, as a map or a schematic, above the numbers. Colours show the loading, arrows the direction of flow. On the map, the width of a line is its capacity, compared with the largest one of its energy carrier. At a moment, the part in use is filled. Small arrows then move with the flow, faster where a line is closer to its limit. **»** below the drawing stops them, and they rest from the start if your system asks for less motion. Or ask the agent: *Stop the moving arrows*. Several branches of an energy carrier between the same two places are one line, with their net flow. With many energy carriers, the mean prices are those where most money changes hands, and **Show more** lists the others. *Over time* has supply, demand and price of the main energy carrier. To see another one, select it in the panel on the left. After another run, small numbers say how the cost, the prices and the demand have changed since the run before. If several networks are open, their charts have the same order of technologies and share a scale. Click *currency not set* to say which currency the costs are in. Move the slider or click the chart to go to a moment, which stays after another run. Drag the line below the network to give it more or less room, and double-click it for the usual height. *By technology* and *By component* have energy, capacities, costs and what was earned.
- **The line below the tabs** says what each view shows: the case, and what is selected of it. Its × goes back to the whole network. *Components*, *Composites*, *Time*, *Optimization* and *Report* do not follow the selection, and the line says so.
- **The overview follows the selection.** Select a bus, a group or any components, on the left or in the drawing, and all of its numbers are those of the selection. A bus stands for everything at it. With nothing selected, it shows the whole network.
- **Statistics** answers most other questions with a chart. It follows the selection, too, in *Prepare* and *Analyze*. If the selection has nothing in the chart, a line above it says so:

![The statistics](docs/statistics.png)

- **Pick a statistic** on the left, such as the energy balance, capacities, costs, revenue or prices.
- **Energy balance** has supply and withdrawal in one chart, with what each technology gives and takes. A battery is on both sides. **Net balance** is the difference, in which what is stored and used again cancels out. A line counts where it brings energy from one bus or region to another, and else only with its losses.
- **Pick a chart** from the list: bars, values over time, a duration curve, a pattern by day and hour, a map with a pie for each place, which adds up all buses there, a Sankey diagram, or a table that you can save as CSV.
- **Group and split** by technology, component type, energy carrier, bus or component. If your buses have a column such as `country`, you can group by it too.
- **Filter** by any of these groups, or switch a column to **All but these** to leave some out, such as the pipelines of a balance. An energy carrier in the filter counts what is at its buses. If you select it in the panel on the left instead, the other views follow, too. A chart that adds up several of them says so. Group or split by energy carrier to tell them apart.
- **Relative to** shows shares of the total in %, how much a case differs from the reference in % of its total, or values for each MWh of demand of the network: what it costs, or how many days a storage lasts.
- **Show the largest** 3 to 30 groups or parts. *Other* sums up the rest.
- **Two statistics on one map**: choose the second one at **Below it**, such as the storage capacity below the capacity. Each place then has two half circles, and each half has a scale of its own. So a map has, for example, electrolysers in GW above and hydrogen stores in TWh below.
- **Over the years** has the years along the axis and one line for each pathway, such as an early and a late way to cut emissions. The years are the investment periods of a network. Or open one network for each year: a name such as `early_2030` tells its year and its pathway, and you can change both below **Year of each network**. The chart takes all networks with a year, unless you choose several on the left. Grouped by technology, or by anything else, each pathway has a chart of its own. A click on a point shows that year everywhere.
- **Sankey diagram** shows the flows of the energy balance from left to right: which sources give energy to each energy carrier, what converts it into another one, and where it ends. Each flow is as wide as its energy. What a converter does not pass on goes to *Losses*, and a heat pump takes the rest *from the surroundings*. What a battery takes and gives back cancels out. A flow that goes back, such as power from hydrogen, runs below the others. It shows one case of the *Energy balance*, in groups of technologies and not of places. Click a technology or a carrier to select its components.
- **New or existing** is a group of the results: what the run has built on a green field, what it has expanded, and what was there before. Like any group, it can split, filter and colour a chart. For other categories, such as your own stages of a project, make a [group](#groups-and-composites).
- **Lines on a map** are as wide as the net flow between two places, with an arrow, or as the capacity. **Lines by** gives them a colour for each technology, for what is new or existing, or for any other group. New and converted pipelines then stand side by side. A map can also show the difference of two networks, runs, scenarios or periods. *Grid size* is the capacity times the length, as in *TW km*, and counts a pipeline once that has a link for each direction.
- **Click a bar, a pie or an entry of the legend** to select the components behind it. The chart stays as it is, so that you can still compare, and what you clicked stays marked. The line below the tabs names it. Press **Only the selection** there to see just that.

**Explain**, below the drawing in *Overview*, opens a section with what drives the results. For a selected component, it also has its numbers and its values over time.

### What drives a result

Click a point in a chart that looks odd, then press **Explain** below the drawing. The section that opens says what sets the price at that moment: which units would serve one more MWh, what each adds to the price, and which full lines keep cheaper supply away. For a selected component it first says why it runs as it does, for example why wind is curtailed, or when a battery gives back what it stores now, and why it has its capacity. With no moment chosen, it sums up the whole period. For a limit, such as one on CO2, it gives the price: what one unit less would cost. The statistic **Price of limits** compares it between cases.

- **Follow the causes.** Each name in the text is a link that selects the component, and the explanation follows. **Back** returns.
- **Ask the agent** sends the question to the chat, and the explanation stays beside the answer. The agent starts from the same explanation, and can go on from there.

The panel at the bottom says what the app is doing: the **Log** of all changes, the **Solver** and the **Terminal**.

Units come from the column `unit` of the buses, and are MWh without one. So carbon is in tonnes, if its buses have a unit such as `t_co2`. A chart adds up one unit only, and says so if it leaves out another.

Charts call a technology by the *Shown name* of its carrier and paint it in its *Colour*. Changing them keeps the results up to date. A chart in a report that keeps its numbers has the names from when it was made or renewed.

The numbers are those of PyPSA's own `n.statistics`, and the agent reads the same ones. Ask it, for example, why the price rises in the evening.

With investment periods, costs are those of one year in the period. PyPSA multiplies them by the weight of the period, which has its length and discount.

### What changes between two cases

Press **What changes?** under *Cases* to ask the agent what differs between the networks, scenarios or periods that you compare, and why. Or ask in your own words. It looks at what differs in the inputs, custom constraints included, and then at what follows from it: the total cost and which technology it comes from, supply, capacities, prices and what sets them, and which lines and links are full more or less often. While one of both has no results, it compares only the inputs.

The agent can also colour the map or the schematic in the *Overview*: where the mean price and the mean use of the branches rise, in red, or fall, in blue. The × in the legend brings back the results, and so does a click on a time. The colours are drawn on the network that is shown, and what the other one does not have is pale.

To keep a comparison, or to read one without the agent, press **Comparison** in the *Report* and choose both cases. That of two scenarios or periods follows each run. That of two networks or two runs of a sensitivity stays as it was, because they may be gone later. The report says when one of both has changed since, and **Update it** renews it while both are there.

### Write a report

**Report** holds a report about the network. Let the agent write it, start with a summary, or put it together on your own.

- **Add** a section, text, a chart, numbers, an explanation, a comparison or the setup with the buttons above the page. **Add to report** beside a chart in *Statistics* and in an explanation takes what you see there, also several networks, scenarios, periods or runs side by side, and the chart over the values of a [sensitivity](#sensitivity-to-one-value). A map can go in, too, and needs one energy carrier if it is about prices.
- **A card says what was added.** Give it a title there, choose its section, or take it out again, without leaving *Analyze*. The next one goes to the same section. A number beside *Report* counts what is new.
- **Sections, figures and tables have numbers**, which stay right when something moves. The title of a chart and the text below it are its caption. **Refer to** in the form of a text puts in a link such as *Figure 3*. It is written as `[@id]`, and the report marks a link whose target is gone.
- **The outline** is on the left while the report is open. Click a part to go there. A dot says that it needs a look, for example because its numbers are of an earlier run.
- **Open in Analyze** shows a figure in the live views, with its networks, runs and selection. Look closer, or change the chart. A bar above it leads back to the report, and has **Update Figure 3**, which keeps the title and the text, and **Add as a new one**. Or ask the agent: *Open Figure 3 in Analyze*.
- **Two figures side by side**: choose *Half* for the **Width** of both in their forms. A map can also show another open network than that of the report. So a report has, for example, the hydrogen grid of two scenarios beside each other. Maps of the same statistic that follow each other at half the width have the same scale for circles and lines, and show the same area.
- **Edit** what the pointer is on: change it, move it or remove it. You and the agent work on the same report. What you have typed stays while the agent works on the rest. The report has its own undo.
- **Charts and numbers follow each run.** Text does not. If its numbers were not written for the last run, the report says so, and the agent can correct them.
- **What compares networks or runs keeps its numbers**, as a chart or a comparison. It is still there without the other network, and after the next sensitivity. So a report can have the charts of several sensitivities. If something has changed since, the report says so, and **Update it** takes the new numbers. Or ask the agent: *Update the charts in the report*.
- **Click a time in a chart** to see what drives that moment.
- **Save it** as an HTML file that opens in any browser, or as PDF. The report is also part of the network file.

## Work with the agent

The agent is always on the right. Write what you want. For example:

> Add a 500 MW wind farm in Bremen, connect it to Hamburg and Hannover, and optimize.

- **You decide on its changes.** The agent works on a copy first. A bar above the views sums up what it proposes, and the map, the schematic and the tables in *Prepare* mark it: green is new, amber is changed, red goes away. **Apply** makes the changes as one step for undo, **Discard** drops them, and the **×** next to a change leaves out only that one, with what depends on it. If the agent has more to do, such as optimizing, it goes on after you apply.
- You can edit meanwhile. The proposal follows your changes, and says so if a part no longer fits.
- Opening another network, taking back a change of yours and overwriting a file need your confirmation. When you save the open file yourself, it does not ask.
- Without **Preview changes first**, its changes happen at once. You can undo them.
- If an answer breaks off, **Try again** sends your message once more.
- It sees what you have selected, and can do everything in the GUI that you can do. For example: *Show the results on the map*, *Select Munich and zoom in*, *Show the costs by country as a table and save it*, or *Sort the lines by length*.
- **It can link to views in its answer.** For example: *I want a map of the curtailment of wind, and how it changes over time*. A click on such a link opens this chart, map or table, with the network and the selection that belong to it. It shows the results that are there when you click, and says so if what it shows no longer exists.
- It changes many components in one step, also thousands. For example: *Double the capacity of all solar in Germany*, *Add a battery at every AC bus*, or *Delete all lines below 100 MVA*.
- What is yours to decide stays yours: it can ask to apply its changes or to turn the preview off, but you confirm it.
- The log shows who did what and when.

The chat runs the [Claude Code](https://code.claude.com/docs) on your computer with your own sign-in. The app never sees your password or key. It was tested with version 2.1.358, and older ones may miss an option that keeps the chat away from your files. If you are not signed in yet, the **Terminal** tab starts Claude Code, which asks you to.

### Tokens and commands

The line below the message says how many tokens the agent has read for its last step, for example *41,203 of 200K tokens*. That is its instructions, its tools and the conversation, also what came from the cache of the provider. It reads them again for each step, so a long conversation makes it slower and uses more of your plan.

- The number is what the model has counted, never an estimate. If a model does not tell it, the line says so. The limit is that of the model. Claude Code tells it at the end of the first answer, and some servers of local models never do.
- From 80 % of the limit on, the line suggests to shorten the conversation.

Type `/` for the commands:

| Command | |
| --- | --- |
| `/clear` | Start a new conversation, like the button below the chat |
| `/compact` | Go on with a summary of the conversation, which has fewer tokens. The messages stay on the page. The agent writes the summary, so this takes a moment, and it helps only if the conversation is long |
| `/optimize` | The same as the button **Optimize**, with your solver settings |

With more words, such as `/optimize only the first week`, it is a message to the agent. Or ask the agent: *Shorten our conversation*. It does so after its answer. Before it starts a new conversation, you confirm it.

### Use a local model

A model on your own computer can answer instead of Claude. What you write and what it reads of your network then go only to that model. Press the button with the name of the model below the chat, choose *A local model*, and pick one. Or ask the agent: *Let a local model answer from now on*. You confirm it, because it decides who gets the conversation.

1. Install [Claude Code](https://code.claude.com/docs) or [Pi](https://pi.dev), and choose it as *Program that runs it*. It runs the chat, but needs no sign-in for this. Pi starts faster, is made for models of any kind, and sums up a long conversation before the model forgets it.
2. Start [Ollama](https://ollama.com), [LM Studio](https://lmstudio.ai) 0.4.1 or later, or `llama-server` of llama.cpp. The address is that of Ollama at first. For LM Studio it is usually `http://localhost:1234`.
3. Download a model there that can call tools.
4. Give it a context length of at least 16,000 tokens, better 32,000 or more, for example with `OLLAMA_CONTEXT_LENGTH=32000`. Ollama often takes only 4,096 by itself, and then leaves out the start of what it was told without a word. GridDuet says so after the first answer. LM Studio and llama.cpp tell it as well.

- **It starts with few tools.** All tools need about 30,000 tokens before your first question. With *Start with few tools* it is about 7,000: the model gets those for everyday work, and looks up the others when it needs them. It can still do everything. Turn this off for a model with 64,000 tokens or more.
- **Expect more mistakes than with Claude**, above all in long tasks such as variants, comparisons and reports. Keep *Preview changes first* on.
- Another model does not know what was said before in the chat.
- **Models with `cloud` in their name are not local.** Ollama lists them beside the others, but runs them on its own servers. GridDuet never picks one by itself, and the agent has to ask you.
- Your sign-ins and keys are not sent to that server, and your own settings of Claude Code or Pi do not count for a local model. The choice is kept in `~/.config/gridduet/model.json`.

Anthropic does not support other models in Claude Code, so an update can break this. Claude Code was tested with Qwen3.5 9B in llama.cpp, see [Try the agent on real requests](#try-the-agent-on-real-requests). Pi was tested with a scripted server only.

### Use ChatGPT or another provider

[Pi](https://pi.dev) is another program for the chat. It can use a ChatGPT plan, GitHub Copilot and the keys of many providers. Install it with `npm install -g @earendil-works/pi-coding-agent`, run `pi` in a terminal and type `/login`. Then choose *Another provider, through Pi* with the button below the chat, and one of its models.

Pi gets all PyPSA tools and nothing else: no files, no shell, and none of your own extensions, MCP servers and skills for Pi. The provider that you choose gets what you write and what the agent reads of your networks, so you confirm it if the agent wants to change it. It was tested with Pi 1.12, but not yet with a real provider.

### Talk by voice

You can talk with the agent, and it reads its answers aloud. The desktop app has what this needs. In the browser it is optional and needs one more package:

```bash
uv sync --extra voice
```

Press **Talk** below the chat. The first time, it offers to download the speech models, 618 MB. They need 780 MB in `~/.cache/gridduet/speech`, and about 1 GB of memory from then on until you stop the app.

- **Just talk.** After a short pause, what you said appears in the chat and goes to the agent. What you say while it works waits until it is done.
- **Interrupt it by talking.** It then stops speaking, but goes on with its work. Say *Stop* to stop that, too. If it hears itself through your loudspeaker, use headphones or turn this off in the settings beside **Talk**. The microphone then pauses while the agent speaks. The desktop app on Linux cannot take out this echo, so this is off there. With headphones, you can turn it on. It stays on, so turn it off again before you use the loudspeaker.
- **Applying its changes stays a click**, because speech can be misheard. Keep *Preview changes first* on, and watch names and numbers in the chat.
- **Your voice stays on your computer.** Only the text goes to the model of the chat, like any other message.

Only one window talks at a time, the last one that you started. It is made for English and German. Other European languages are recognized too, but numbers may be read out wrong.

[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) runs the models: [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) by NVIDIA (CC-BY-4.0) recognizes speech, [Supertonic](https://huggingface.co/Supertone/supertonic-3) by Supertone (OpenRAIL-M, with some limits of use) speaks, and [Silero VAD](https://github.com/snakers4/silero-vad) (MIT) finds the pauses.

### The terminal

The **Terminal** is for those who know Claude Code. There it can also use files and the shell. To use an agent outside the GUI, copy the `claude --mcp-config …` command that `gridduet` prints at its start. The file it names is valid until you stop `gridduet`. Changes from all of these are previewed in the same way.

## Security

The server listens on `127.0.0.1` only. It checks the host name, the `Origin` header and a token for every request, and for all WebSockets. You and the agent have different tokens. The agent's token cannot grant confirmations, and applying a proposal needs one.

**In the chat**, the agent has only the PyPSA tools: no shell, no web except the download of the presets and the published data, and no files except networks and CSV files in the workspace. It ignores your other MCP servers and any Claude Code settings in the workspace folder. Hooks in your own Claude Code settings still run.

> [!WARNING]
> **The terminal can do more than the chat.** Claude Code runs there with the rights of your user account. It can run commands and change files outside the workspace. Previews and confirmations cover the PyPSA tools only. A shell command such as `rm network.nc` does not pass through them.

Claude Code asks before it runs commands, unless your own settings allow them. The PyPSA tools run without a question, because the GUI already previews changes and asks before it overwrites a file.

**To leave the agent only the PyPSA tools**, start with:

```bash
uv run gridduet --terminal 'claude --mcp-config {mcp} --strict-mcp-config --tools "" --allowedTools mcp__pypsa'
```

- `--tools ""` removes the built-in tools, such as the shell and file access.
- `--strict-mcp-config` ignores your other MCP servers.

**To let it read files but not change them**, use `--tools "Read"` instead.

**To be asked before each PyPSA change**, leave out `--allowedTools mcp__pypsa`.

The desktop app has no `--terminal` option yet. It always starts Claude Code with the default permissions.

These options restrict Claude Code, not the terminal: hooks in your Claude Code settings still run. For a hard limit, run `gridduet` in a container or as a separate user.

## How it works

```
GUI ── POST /api/actions/{name} ──┐
                                  ├── registry ── session (network, selection, undo, log)
Agent ── /mcp ────────────────────┘                  │
GUI ◄──────────── /ws/events: every change ──────────┘
```

Each message in the chat starts Claude Code once, without a window. It continues the conversation by its id and uses `/mcp` like any other agent.

The voice is only another way to use the chat. The page records and plays sound, and `transport/voice` turns it into messages of the chat and reads the answers.

Each function exists once, as an action. The HTTP route, the MCP tool and the TypeScript types all come from it.

### The golden rule

**The agent can do whatever a user can do in the GUI.** Two things keep it true:

- Every action is a tool of the agent. There is no way to hide one. If the human has to decide, give the action a `confirm`.
- Every control says in `data-agent` how the agent does the same, with the name of an action or of one of its arguments. `npm --prefix frontend run check` fails if a control says nothing, or names something that does not exist. CI and the build run it, too.

```tsx
<select data-agent="show_table.type" onChange={…}>
```

The agent must also know what a user sees. A view tells it with `useTold(…)`, in the words of the action that changes it, and `get_state` returns that as `view`.

An action that edits components takes many at once, because each call of the agent takes seconds. With `where`, `all_of` or `for_each_bus` from `core/where.py`, it need not even list them. Give PyPSA all of them in one call as well: adding 1,000 buses one by one takes half a minute, and a tenth of a second together.

What only changes a view, such as a filter or the zoom, lives in the browser. An action for it calls `s.show(…)`, and the view follows with `useRequest(…)`, see `features/views/actions.py` and `core/opened.ts`. Prefer another argument to another action, because a long list of tools makes the agent slower.

The check knows a few words for controls without an equivalent, listed in `frontend/check-controls.mjs`: steps within a form or dialog, the conversation itself, the answer to a confirmation, the terminal, and folding a list. It cannot tell if an action really does the same, so test that. It also does not see input that a package handles without a handler in JSX, unless its name is in the script.

The code has three layers in the backend and four in the frontend. Each may use only the ones below it, and a feature may not use another feature. CI checks both.

| `src/gridduet` | Content |
| --- | --- |
| `cli.py`, `worker.py`, `typescript.py` | Start, the process that optimizes, and the TypeScript types |
| `transport/` | The ways in: HTTP, WebSocket, MCP, the chat and the terminal, with the access checks |
| `features/<name>/` | Actions |
| `core/` | Session, open networks, undo, log, proposals, runs, action registry, component catalogue |

| `frontend/src` | Content |
| --- | --- |
| `shell/` | Layout. It finds the features by itself |
| `features/<name>/` | Panels |
| `ui/` | Shared parts, such as the charts |
| `core/` | API client, store, generated types, component catalogue |

### Links in answers

`create_links` in `features/links/actions.py` makes the links that the agent writes into the chat. A link is a list of actions that only change the views, with their arguments. It is tried when it is made, and a `ViewLink` keeps what it leaves out, such as the selection, as it was then. It follows a new name, as the selection does. What only the browser knows, such as the drawing, is not kept. The chat calls `open_link` for a click. If another action only shows something, add it to `ViewName`, and say with `shows` in its `@action` if its numbers depend on the shown cases. The links end with the server, as the conversation does.

### What the agent reads

All that a tool says costs context in each later turn of the conversation, so `transport/mcp.py` keeps it short:

- **Definitions.** Claude Code gets the tools in `AT_ONCE` in full, and of the others only the names. It loads one with its own tool `ToolSearch` when it needs it. So give an action a name that says what it does, and a first sentence that is enough to choose it. Add one to `AT_ONCE` only if most conversations need it.
- **Answers.** They leave out what is empty. Keep what the agent may send back, such as a capacity or the stages of a workflow, exactly as it is, and test that. If an answer also has what only the page needs, such as colours, or repeats something, give the action a `tell`. It gets the answer and returns what an agent reads. The page still gets all of it.
- **Waiting.** `optimize`, `run_sensitivity` and `run_workflow` have `wait`, so that the agent need not ask again whether they have ended.

After a change here, [try the agent on real requests](#try-the-agent-on-real-requests).

### Few tools for local models

`build_small_mcp` in `transport/mcp.py` offers the same actions at `/mcp/small/`. Those in `EVERYDAY` are tools of their own, with shorter schemas. `find_tools` lists all others and describes them, and `use_tool` calls them. So a new action is there without any other change, and confirmations and the preview work as usual. Add one to `EVERYDAY` only if most conversations need it. `transport/local.py` has what Claude Code needs to use another model, and `core/model.py` the choice.

The chat reads the tokens from the events of each message, see `_count` in `chat.py`. To shorten a conversation, it sends `/compact` to Claude Code, or runs the command that `pi_extension.js` adds to Pi. A summary has no count of its own, so the number is missing until the next answer.

For Pi, `transport/pi.py` starts it and translates its events into those of Claude Code, which `chat.py` reads. `pi_extension.js` runs inside Pi and gives it the tools.

### Open networks

A `Document` in `core/document.py` is one open network with its undo steps, runs, results and proposal. The session has all of them, and `s.network`, `s.inputs`, `s.results` and so on are those of the shown one. So a feature works with one simple network and need not know that there are more. Only what compares goes through `s.documents`, as `compared` in `features/results/actions.py` does.

The human can show another network while the agent works. Then the next call of the agent fails and says so, so that it never changes the wrong one. An action that names its network itself, or tells which one is shown, has `any_network`.

### Presets

`features/files/presets.py` lists them. A file with a checksum is refused if it is another one. PyPSA still replaces two of its examples, so these have none. Archives such as those on Zenodo have up to 24 GB, so `start` and `size` say which bytes of an archive hold the one network, and only these are downloaded. A download goes on where its connection broke.

`open_preset` returns at once, as `optimize` does. A thread in `downloads.py` does the rest, and `get_state` says how far it is.

### Published data

`features/data/catalogue.py` lists the datasets, each with a version, a licence and the checksum of its files. They are kept by version, so a new version never changes an old one. To update a dataset, change its version, links, sizes and checksums.

To add one, write its entry, a reader in `tables.py` that gives one tidy table, and the step that uses it in `steps.py`. Its options go into `core/recipe.py`.

`prepare_network` never downloads. A proposal runs again after each edit of the human, which has to be quick and give the same every time. The recipe is in `n.meta`, so it is saved, undone and proposed with the components. The agent gets only a few rows of a table. The values go from the file into the network and not through the conversation.

### Large networks

The schematic can have thousands of cards and branches, so it has to skip what has not changed. After each edit, `core/reuse.ts` keeps the objects of all components that say the same. So an effect that has to run after each load depends on `itemsRead` in the store, and not on an item. What all cards or branches have in common, such as the zoom or whether they fade, is an attribute of the container in `schematic.css`. From far away, `FarBranches.tsx` draws all branches in one picture, because the library makes a component for each. The library also gets the size and the places before it starts, so that it does not draw everything from close by first. To see the effect of a change, open *H2 and CO2 networks, three weeks*, and select something in the schematic.

The moving arrows on the map are one layer, `features/map/FlowArrows.ts`. The graphics card finds their places from the time alone, so a picture needs no work for each line. If pictures take long, as without a graphics card, the arrows move less often.

What takes long must not hold the lock of the session, or each click waits for it. So an action can return `later(…)` from `core/registry.py`. It prepares its answer with the lock, and finds the rest without it, from a copy or from results, which do not change. `explain_result` does so. `save_network` writes a copy in a thread, and `optimize` starts its process in one. NetCDF is not safe with threads, so all files go through `load` and `save` in `core/parts.py`. The files of a run are not compressed, because that takes ten times as long.

### Grouped hours and a rolling horizon

`core/grouping.py` takes snapshots together and gives the results back to all of them, because a file has one value for each. Its meta data keep the size of each group, so `settings.optimized` can show what was optimized. Views therefore need not know about groups, as they do not know which snapshots were chosen. Segments use Ward's method as in tsam, which PyPSA uses, but tsam does not work with this version of pandas.

`features/optimization/rolling.py` uses `optimize_with_rolling_horizon` of PyPSA. It adds the plan, as fines in the objective of each window, and stops at a window without a solution. Both are settings of the network, so a sensitivity and the stages of a workflow have them, too.

### Statistics

`n.statistics` goes through all time series on every call, which takes seconds for a year of a large network. So `features/results/facts.py` calls it once per statistic, for each component and each of its buses, and keeps the result as long as the run. Groups and filters are then sums over a small table. Values over time are products of two matrices, which tests compare with PyPSA.

Snapshots can stand for more hours than one. As in PyPSA, energy and power count with `snapshot_weightings.generators`, and prices and money with `snapshot_weightings.objective`, see `hours_of`.

To add a statistic, add a property to `Facts` and an entry to `METRICS` in `features/results/metrics.py`. It then appears in *Statistics*, and the agent can ask for it. A statistic of the inputs belongs to `InputFacts` in `features/results/inputs.py` instead, and its entry has `source="inputs"`.

### Explanations

An explanation is calculated, not written by a model, so the user and the agent get the same one, with `explain_result`. `features/results/explain/marginal.py` solves a small linear problem around the solution at one moment: what would serve one more MWh at a bus? It takes its costs from the prices of the run, so that the parts always add up to the price. `price.py`, `operation.py` and `capacity.py` put that into sentences, each with the components it names, and `explain.py` puts them together.

### Changes

`features/results/changes/changes.py` compares two simple networks, each with one scenario and one period of an open network, and writes sentences like those of an explanation. The inputs are those of the run, which has kept them, so an edit after it does not mix causes and effects. `core/changes.ts` holds the two cases that the *Overview* has in its colours, and the answer about them. Prices have a scale of their own for each unit, or those of CO2 would hide those of electricity.

### The report

A report is a list of blocks, see `features/results/report/report.py`. A block keeps what to show and not its numbers. Only what is about other networks or runs keeps its numbers or sentences, because these may be gone, see `kept.py` there. Each has a mark of its sources, which tells whether they have changed. A kept chart is drawn by the same views as in *Statistics*: `AnswersContext` gives them the answer that they would ask for. It is no part of the network, but a *note* beside it: `Session.note` keeps something in the network file without making the results outdated.

Numbers of sections, figures and tables are not stored either, see `numbering.py`. The way between *Analyze* and the report is in `core/figures.ts` of the page: what is open there, and what was added last. `show_report_block` opens both directions.

### Add a feature

Write an action in `src/gridduet/features/<name>/actions.py`, beside an empty `__init__.py`:

```python
@action(summary=lambda s, factor: f"Scale loads by {factor}", edits_network=True)
def scale_loads(s: Session, factor: float) -> Json:
    """Multiply all constant loads by a factor."""
    s.network.loads.p_set *= factor
    return {"factor": factor}
```

The agent can use it at once, with preview, undo and a log entry. Update the TypeScript types with `uv run python -m gridduet.typescript`.

For the GUI, add `frontend/src/features/<name>/index.ts`. The panel appears without any other change:

```ts
export default defineFeature({
  panels: [{ id: "scaling", title: "Scaling", slot: "bottom", order: 40, component: Scaling }],
});
```

In the component, `act("scale_loads", { factor: 1.1 })` calls the action. Its button gets `data-agent="scale_loads"`, see [the golden rule](#the-golden-rule). The slots are listed in `core/panels.ts`. With `keys: "Mod+L"`, keys open it. Add the id of the panel to `src/gridduet/core/panels.py`, so that the agent can open it. Tests go to `tests/features/<name>/`.

Offer a button in the command palette, too, with `useCommands([{ title: "Scale loads", section: "Network", run }])`. It can have `keys`, and `slash: "scale"` also makes it `/scale` in the chat. The line above says how the agent does the same, as for a control: `// data-agent: scale_loads`.

The look is in `shell/theme.css`: colours, corners and shadows. Colours on the map are in `core/colors.ts`, and those of the component types in the catalogue.

Each colour has a light and a dark value. In a style sheet, use a variable of `theme.css` instead of a colour. In code, read `palette()` while you draw. What is kept between two drawings, such as in `useMemo`, also depends on `isDark` of `useTheme()`. A colour that comes from the server or the network, such as that of a technology, goes through `visible(…)`, so that black coal can be seen in the dark. The file of a report is always light.

A network can have scenarios and investment periods. `core/parts.py` takes one of them out as a simple network, so a feature does not have to know them: read inputs from `s.inputs` and results from `s.results`. To change values, use the functions in `core/grid.py`, which work in one scenario or in all.

### Remove the voice

Nothing else needs it, and networks hold nothing of it. Delete `transport/voice`, `features/voice` in the backend and in the frontend, and `fake_speech.py`, `test_voice.py`, `features/voice` and `test_talk_with_the_agent` in the tests. Then take out what mentions them: the route in `transport/server.py`, the type in `typescript.py`, `set_voice` in `core/opened.ts`, the `voice` extra and `num2words` in `pyproject.toml`, and this text. In `chat.py`, `note` and `is_writing` are only for the voice. In `desktop`, take out `--extra voice` and the pattern with `sherpa_onnx` in `build_runtime.py`, `Speech` and `MISNAMED` in `check_runtime.py`, the microphone in `main.rs`, `webkit2gtk` in `Cargo.toml`, and the two `.plist` files with `entitlements` in `tauri.conf.json` and their checks in `desktop.yml`. At last, run `uv lock` and update the TypeScript types.

### Add a component type

Add an entry to `core/catalogue.py` and update the TypeScript types. The type then appears in the explorer, the table, the schematic, the map and the results, and the agent can edit it. Its attributes decide how: a type with `bus` belongs to a bus, one with `bus0` and `bus1` connects them. With `measure` it gets a result table.

Related types share a colour, because few colours are easy to tell apart. The symbol tells them apart. On the map, a picture shows the technology instead. `core/technology.py` finds it from the name of the carrier, and `features/map/technology.ts` falls back to one for the type. Its colour is that of the carrier in the network.

### Names of carriers

PyPSA has no list of technologies, only the names that the author of a network has chosen. All that the app guesses from them is in `core/technology.py`: colours, pictures, typical emissions, and which generators depend on the weather. The page gets the same list. Add a word there and nowhere else, and let no result depend on it.

### Add a step to a run

A run is a list of steps, each with its own status and result. **Optimize** starts one with a single step, `optimize`. A sensitivity has a step for each value, and a workflow one for each stage. The steps of a sensitivity are `apart`: each starts from the inputs of the run, not from the step before, and goes on if another one fails. `core/batch.py` keeps what they found. Register another kind with `@step` in a feature, see `features/optimization/steps.py`. If steps depend on each other in another way, register one function for the whole plan with `@whole_plan`, as a workflow does.

### Runs in a file

`core/kept.py` puts the runs of a batch into groups of the NetCDF file, `gridduet_runs/0` and so on, which PyPSA does not read. `gridduet_runs` has a text that says what was run, and for each run where its variables are: in its own group, in that of an earlier run, or in the network itself. Raise `VERSION` if an older app could not read what you change. If the runs cannot be read, the network opens without them and says why, and the next save asks before it replaces them.

### Workflows

PyPSA has no workflows yet, only two proposals: [a chain of stages](https://github.com/PyPSA/PyPSA/issues/1485) and [the handover](https://github.com/PyPSA/PyPSA/issues/2292) of results from one to the next. `src/pypsa_workflows` is a prototype of both. It needs only PyPSA, knows nothing of the app, and CI checks that, so that it can move into PyPSA. Its [README](src/pypsa_workflows/README.md) says how to use it in Python, where each part would go and what differs from the proposals.

The app adds only three things. `core/workflow.py` keeps the recipe as a note beside the network. `features/optimization/workflow.py` has the actions, and runs each optimization with the settings and messages of a single one. And `core/batch.py` keeps the results of the stages as cases, as it does for a sensitivity. Change how stages work in the package, not in the app.

The desktop app in `desktop` adds no functions. It starts the Python server, always on the same port if that is free, because the page keeps its settings for one address. It shows its page in a window, and stops it at the end. The page gets no access to Tauri commands.

## Develop

```bash
uv run playwright install chromium
uv run pytest
uv run ruff check . && uv run mypy && uv run lint-imports
npm --prefix frontend run check
npm --prefix frontend test
```

The browser tests are in `tests/gui`, one file for each topic. They share the page, from `conftest.py` there, and the helpers in `tests/gui_parts.py`. They need the frontend, built with `npm --prefix frontend run build`. `uv run pytest -m "not e2e"` skips them. Set `CHROMIUM_PATH` to use a Chromium you already have.

For a frontend that reloads as you edit:

```bash
uv run gridduet --no-browser --dev-origin http://127.0.0.1:5173
npm --prefix frontend run dev
```

Then open the printed address with port 5173 instead of 8765.

### Try the agent on real requests

The tests play the agent with a script, so they cannot tell if a real one understands its tools. `evals` can: it sends 34 typical requests, such as *double all solar in Germany*, through the chat to the real agent. It plays the human too, who applies what is proposed, and then looks at the network, the results and the views. Do this after a change of the tools or of the prompt. It needs a model, so CI does not run it.

```bash
uv run python -m evals.run --jobs 4 --save claude.json
uv run python -m evals.run --local http://localhost:11434 --compare claude.json
uv run python -m evals.run double-solar question --repeat 3
```

- The first one uses Claude Code with your sign-in, and so your plan. `--claude 'claude --model sonnet'` takes another model.
- `--local` takes the address of a local model, `--model` its name, and `--with-pi` runs it with Pi. On a computer without a graphics card, a request can take 10 minutes, so also raise `--timeout`.
- Words choose requests by their name or tag, such as `many`, `few`, `limit`, `question`, `view` and `rare`.
- `--save` keeps each call with its arguments and errors. Look at the errors also if a request went well: each one is a tool that the agent has misunderstood.

To add a request, write it into `evals/requests.py` as a person would say it, with a check of what should be different. A check must fail if the agent does nothing, which a test makes sure of for the example network.

Use the browser for daily work. To check the desktop window without building an installer, run `npm --prefix desktop run dev` with a built frontend. It uses the Python of this repository.

## Limits

- Published data covers Europe, and only the datasets of the catalogue. Profiles of wind, sun and rivers are not among them. Hydro plants with a reservoir are left out, because the data does not say how much water flows in.
- The power plants of the published data run in all investment periods, also after they would close.
- Line types and transformer types are kept and used, but not shown.
- Areas can be imported, created around the buses and deleted, but not drawn by hand or changed one by one. The proposal of the agent names new areas, and the map draws them once you apply it. Only the map has them, not the schematic and not the map in *Statistics*.
- The GUI does not offer new storage units, because PyPSA is going to replace them with stores. Existing ones can be edited.
- A link or process gets a third bus only through the agent, with `bus2`. After that, the table shows it too.
- Scenarios and investment periods cannot be added or removed one by one. Only undo takes them all away again.
- Only *Statistics*, the agent and the *Report* compare networks. Only they and the charts of a report compare scenarios and investment periods. All other views show one of each.
- One optimization runs at a time, also with several open networks.
- Custom constraints lose comments in their YAML. Python code for linopy (`extra_functionality`) is not supported.
- An explanation cannot trace transmission losses. With them, it often finds nothing that sets a price, and says so.
- A sensitivity has up to 25 values of one number. It can scale a time series, but not replace it with another one. It cannot change two values at once.
- A workflow cannot repeat stages until something holds, and always runs all of them. Its power flow does not work with scenarios, investment periods or DC grids with lines, and fails if a snapshot does not converge.
- The other ways of PyPSA to optimize, such as with security constraints, are not in the settings.
- A rolling horizon does not work with scenarios, investment periods, or a custom constraint that adds up the whole time. Its results have no shadow price for a limit over the whole time. If such a limit is very tight, the last window can have no solution.
- With grouped hours, the shortest times on and off are rounded to groups of the mean length. In the file, all snapshots of a group have the same dispatch.
- A number that a custom constraint reads from a component is the same in all scenarios.
- The results do not show the shadow price of a custom constraint yet. An explanation counts its effect as part of the cost of a unit.
- Day patterns in a report show one case only.
- Undo goes back 50 steps. A new change ends redo.
- Solver options that could write files are refused. Options are supported for HiGHS and Gurobi.
- The conversation with the agent ends when the server stops.
- The voice has been tested with recorded speech only, not yet with a real microphone and loudspeaker. In the desktop app for macOS, it has not been tried at all.
- The log ends when the server stops.
- Reloading the page ends the terminal session.
- The desktop app keeps its settings, such as the dark look, for its usual port, 28765. While something else uses that, such as a second window of the app, it takes another one and starts without them.
- The map background comes from [OpenFreeMap](https://openfreemap.org) and needs internet. Without it, the background is plain.

## Licence

[MIT](LICENSE). GridDuet is an independent project and not affiliated with Anthropic. It starts the Claude Code that you have installed, and you sign in with your own account.
