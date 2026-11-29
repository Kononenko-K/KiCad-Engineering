# How to read the figures

[Back to the gallery](../README.md)

The [full-board view](images/assembly-studio.jpg) and [connector close-up](images/assembly-detail.jpg) are path-traced in Blender Cycles from the same KiCad assembly. Light grazing the solder mask reveals the copper pattern beneath it. Each study below answers a different question about PCB geometry.

| Figure | What it shows |
| --- | --- |
| [Power distribution](images/memory-rail.png) | Current density in the same copper window under the same total DC load. The millivolt figures report voltage drop at a loaded pad. [DC method](../kicad-engineering/references/multilayer-pdn.md) |
| [Camera connector](images/camera-connector.png) | The shaded region is where the **centre** of a pair can fit after allowing for clearance, conductor widths and spacing. Its sampled Voronoi ridges identify local corridors. [Window method](../kicad-engineering/references/window-maps.md) |
| [Signal flight time](images/path-delay.png) | Delay follows each trace and the part of each via barrel that the signal traverses. Package and cable delays are outside this estimate. [Path method](../kicad-engineering/references/quick-analysis.md#measure-a-physical-signal-path) |
| [Electric field](images/electric-field.png) | A 2D electrostatic solve gives potential. Field strength is the magnitude of its spatial gradient. A second solve in vacuum supplies the reference capacitance for differential impedance. The mask profile is an input assumption. [Section physics](../kicad-engineering/references/quick-analysis.md#supported-section-physics) |
| [Via response](images/via-response.png) | A separate 3D openEMS model excites four ports in turn. Each bar is the largest change in a complex S-parameter when the run time doubles, across all port pairs and sampled frequencies in that band. This tests time-window sensitivity, not overall channel accuracy. [Four-port method](../kicad-engineering/references/quick-analysis.md#experimental-cached-four-port-via-coupon) |
| [Fabrication notes](images/fabrication.png) | The framed image shows the original KiCad sheet. The notes and stackup retain the drawing’s layout. |
