# System concept

Status: conditional. A conditional concept has checks that failed or could not be decided; they are listed below. The checks compare the statements of this concept with each other; they do not show that a mechanism works, is safe or can be built.

## Requirements

| id | group | level | requirement | limit | met when | shown by | bound | from | rev |
|---|---|---|---|---|---|---|---|---|---|
| R01 | workflow | must | Uncapping: remove the screw cap from an empty, capped vial and keep the cap for the same vial. |  | For each of the 4 vials the screw cap is taken off the empty capped vial and waits on a place that belongs to that vial until its capping operation. | check at concept (batch); not covered: that the thread is fully released and the cap is not damaged | as written | Request 1, steps list, step 1 | 1 |
| R02 | workflow | must | Solvent dispensing: add 10.0 mL of ethanol (within +/-1 %) to the open vial. |  | Each open vial receives 10.0 mL of ethanol within 9.90 to 10.10 mL, delivered after uncapping and before the powder is added. | check at concept (batch); not covered: the delivered volume of 10.0 mL +/-1 % (it is measured gravimetrically on the real device) | as written | Request 1, steps list, step 2 and Samples block (Solvent) | 1 |
| R03 | workflow | must | Powder weighing: weigh out a target mass of powder (0.10 to 1.50 g per vial, within +/-1 % of the target or +/-2 mg, whichever is larger) and record the mass. |  | For each vial the powder mass on the balance is within +/-1 % of the target or +/-2 mg, whichever is larger, and the balance reading is recorded for that vial before the powder is added. | check at concept (batch); not covered: the mass accuracy of +/-1 % or +/-2 mg (shown by a gravimetric test of the real doser with each powder); that the mass is recorded | as written | Request 1, steps list, step 3 and Samples block (Powder mass) | 1 |
| R04 | workflow | must | Powder addition: put all of the weighed powder into the vial that holds the solvent. |  | After the addition the weighing vessel holds at most 1 mg of powder (checked by weighing it empty) and nothing lies on the bench or the nest. | check at concept (batch); not covered: the recovered fraction of the powder (residue <= 1 mg is measured on the real device) | as written | Request 1, steps list, step 4 | 1 |
| R05 | workflow | must | Capping: screw the cap back onto the vial. A capped vial must not leak during stirring. |  | Each vial is closed with its own cap by a screwing motion to a controlled torque (proposal 1.0 N*m, R20) and loses no liquid during stirring (mass change <= 10 mg). | check at concept (batch); not covered: the closing torque reached; that no liquid leaks during stirring (gravimetric test on the real device) | as written | Request 1, steps list, step 5 and Samples block (Capping) | 1 |
| R06 | workflow | must | Stirring: stir the capped vial until the powder is dissolved. The stirring method, speed and time are not decided: propose them with the basis. |  | Each capped vial is agitated by the stated method and speed in rounds, with at most the stated number of rounds, until the check of R21 says dissolved. | check at concept (batch); not covered: that the powder is really dissolved (shown by the optical check on the real device) | result only | Request 1, steps list, step 6 and Samples block (Stirring) | 1 |
| R07 | workflow | must | Return to storage: when the stirring is finished, put the capped vial back into the storage rack, into the place it was taken from. |  | Each finished capped vial stands in the rack place it was taken from. | check at concept (batch, batch_end) | as written | Request 1, steps list, step 7 | 1 |
| R08 | workflow | must | One batch: 4 vials. A batch starts with the empty, capped vials in the storage rack and ends with the same vials, filled and capped, back in their places in the storage rack. No person touches the vials during a batch. |  | All 4 vials start on filled rack places and end capped on the same places; every cap, boat and other item ends where `batch.ends` says. | replay at system (batch, batch_end, replay, end_state) | as written | Request 1, goal and Samples block (One batch, Vial) | 1 |
| R09 | workflow | must | Powder supply: each powder (citric acid anhydrous, benzoic acid, methylparaben) is in a separate capped 20 mL glass vial, which the operator loads before a batch. Each vial gets one powder. |  | Three capped powder vials stand on filled places of the powder rack at the start; each is opened and closed again by the cell; no cap is lost. | check at concept (batch, batch_end) | as written | Request 1, Samples block (Powder supply) | 1 |
| R10 | space | must | Installation space: one flat, level bench top, 1500 mm wide and 900 mm deep, height limit 900 mm; back edge against a wall; a person reaches in from the front only. All modules and the robot arm base sit inside this area and no moving part leaves it. |  | The footprints of all modules lie inside 1.5 m x 0.9 m, do not overlap, and are at most 0.9 m high; no moving part leaves the area. | check at concept (space, layout); not covered: that the moving parts of the arm stay inside the area (the arm is planned in the replay) | as written | Request 2 | 1 |
| R11 | budget | must | Budget: upper limit US$ 75,000 for purchased equipment and parts, fabricated parts and control electronics of the new modules (not the arm, gripper, control PC, consumables, labour). | 75,000 USD | The high cost estimates of all new modules and the cabinet add up to at most US$ 75,000. | check at concept (cost_sum) |  | Request 3 | 1 |
| R12 | power | must | Power: single-phase AC 220 V, 60 Hz, at most 3.0 kW for the whole system including the robot arm. | 3,000 W | The peak power of all modules together, with the arm, is at most 3000 W. | check at concept (power_peak) |  | Request 4 | 1 |
| R13 | power | must | Utilities: compressed air at the bench, one line of dry air at 0.6 MPa; no vacuum line and no gas line. |  | Every pneumatic part runs at or below 0.6 MPa from one line, and no part needs vacuum or gas. | person at concept |  | Request 4 | 1 |
| R14 | safety | must | Environment: open bench in room air at 20 to 25 C; no fume hood or glovebox. |  | No part depends on an enclosure with extraction or an inert atmosphere; devices work at 20 to 25 C. | person at concept |  | Request 5 | 1 |
| R15 | safety | must | Ethanol is flammable: liquid and vapour stay away from ignition sources and hot surfaces, and a vial is open only between uncapping and capping. |  | No heater or hot surface is in the cell; no motor, relay or switch is within 150 mm of an open vial or of the nozzle; each vial is open only from its uncapping to its capping. | check at concept (batch); not covered: the distance of electrical parts from the open vial (read from the CAD later); the vapour concentration | as written | Request 5 | 1 |
| R16 | safety | must | Powder and liquid must not spill onto the bench or reach electrical parts. |  | Every place where powder or liquid is poured or dispensed has a catch tray with a raised lip that holds the whole pour, and no electrical part stands in its drip path. | person at cad |  | Request 5 | 1 |
| R17 | safety | must | No carry-over between vials. |  | Nothing that touches powder or solution of one vial touches the next one: a fresh weighing boat per vial, the nozzle touches no vial, and every vial and cap keeps its own seat. | check at concept (batch); not covered: that no residue stays on the nest, the tilter or the nozzle | as written | Request 5 | 1 |
| R18 | safety | must | People work next to the bench: an emergency stop is reachable from the front, and the operator loads and unloads only while the system is stopped. |  | An emergency stop button stands within 0.3 m of the front edge, cuts the power of the arm and all actuators, and the loading places are at the front. | person at concept |  | Request 5 | 1 |
| R19 | safety | must | No drain at the bench: waste liquid and waste powder are collected in closed containers. |  | Priming and drip liquid go to a closed bottle; used boats with their powder residue stay in the closed boat tray (lid shut); both are removed by the operator after the batch. | check at concept (batch, batch_end); not covered: that the containers stay closed except during a discard |  | Request 5 | 1 |
| R20 | workflow | must | Capping torque: not decided; propose it with the basis. |  | A closing torque in a stated range is applied, measured at the chuck, and logged for each vial. | check at cad (margin); not covered: that the torque is right for the real cap (found by a leak test on the real device) | result only | R05 / Request 1, Samples block (Capping) | 1 |
| R21 | workflow | must | Dissolution check: propose how to check that the powder is dissolved. |  | After each round of stirring an optical reading of the vial decides whether solid remains; the stirring stops when the reading says dissolved or after the maximum number of rounds. | check at concept (batch); not covered: that the optical reading separates dissolved from undissolved powder (calibrated on the real device) | result only | R06 / Request 1, Samples block (Stirring) | 1 |
| R22 | optional | must | Existing equipment: one UFACTORY xArm 6 robot arm with a two-finger electric gripper is the only device that moves vials between modules. |  | Every move of a vial between two modules is made by the arm; every seat the arm serves is within its reach and its gripper room is free. | replay at system (replay, layout) | as written | Optional inputs, Existing equipment | 1 |
| R23 | optional | must | Manual work allowed: before a batch the operator loads empty capped vials, powder and solvent; after the batch takes the finished vials out and removes the waste. No manual work during a batch. |  | No operation of the batch is done by the operator; loading and unloading are before and after the batch only. | check at concept (batch) | as written | Optional inputs, Manual work allowed | 1 |
| R24 | optional | must | Throughput: one batch finishes within 2 h. | 2 h | The replayed batch, from its first operation to its last, takes at most 2 h. | check at system (time) |  | Optional inputs, Throughput | 1 |
| R25 | optional | prefer | Design preference: as few new modules as possible. |  | The count of new modules is the smallest that carries every must requirement; the shared cabinet counts as one. | person at concept |  | Optional inputs, Design preference | 1 |
| R26 | optional | prefer | Fabrication: off-the-shelf equipment and parts preferred; custom parts by 3D printing or simple machining of aluminium plate. |  | Every made part is printable or can be cut and drilled from aluminium plate; all other parts are bought. | person at cad |  | Optional inputs, Fabrication | 1 |
| R27 | optional | open | Control software and scheduling are out of scope. |  | The design names the signal line of every actuator and sensor; no control code is part of it. | person at concept |  | Optional inputs, Out of scope | 1 |

shown by: check = a check a tool runs on the records and the geometry; replay = the batch replayed with the assets, positions only; simulation = a run in the physics simulator, with forces; person = a person looks and says so; test = a test on the real device, outside this project.

- R01: why: First task of the workflow; the cap must come back onto the same vial (step 5), and the vial may be open only from uncapping to capping.. assumes: Cap is a standard screw cap for a 22-400 neck (assumed, see U03); the closure is not a snap or crimp cap.. conditions: One batch of 4 vials followed on paper with the planned operations.. measured by: Follow the cap item of each vial: it leaves the vial seat in the uncapping operation, waits on one seat, and goes back to the same vial.
- R02: why: Ethanol volume sets the concentration of the solution, so the volume tolerance (9.90 to 10.10 mL) is the request's.. assumes: Ethanol of normal laboratory grade at 20 to 25 C; density 0.789 g/mL used only to convert a gravimetric check.. conditions: One batch of 4 vials, operations in order.. measured by: Check that a dispensing operation of 10.0 mL stands between the uncapping and the powder addition of each vial.
- R03: why: Mass sets the concentration. The tolerance is +/-2 mg up to a target of 0.20 g and +/-1 % above it (+/-15 mg at 1.50 g).. assumes: The batch list gives the powder and its target mass for each vial; the list is not part of the request (U01).. conditions: One batch of 4 vials; targets assumed 0.50, 1.00, 0.10 and 1.50 g (U01).. measured by: Check that a weighing operation precedes each addition and that the balance of the weighing module is the one used.
- R04: why: The recorded mass is only the mass in the solution if all of it reaches the vial; what is left in the weighing vessel must be shown to be small.. conditions: One batch of 4 vials, operations in order.. measured by: Check the addition follows the weighing and the solvent of the same vial, and that a residue weighing follows it.
- R05: why: A leak while stirring would change the concentration and wet the stirrer; the closing torque is left to the design.. conditions: One batch of 4 vials, operations in order.. measured by: Check that the cap of each vial returns to that vial in a capping operation before the stirring.
- R06: why: All three powders dissolve in ethanol over the whole mass range, so a short agitation of the closed vial is enough; the way is left to the design.. assumes: Taken as `result`: the request fixes only that the vial is stirred closed until dissolved; the method is the design's.. conditions: Stirring operations with their repeat.. measured by: Check that the stirring is done on the capped vial, as a repeat with a stated maximum number of rounds, and that the time fits R24.
- R07: why: The operator takes the finished vials out of the rack, so each must stand in its own place.. conditions: One batch of 4 vials followed on paper.. measured by: Compare the seat each vial is returned to with the seat it started on.
- R08: why: Defines the batch, its start and its end state.. conditions: Batch of 4 vials replayed by the module models.. measured by: Replay all operations; compare the end seats with `batch.ends`.
- R09: why: The powder arrives in 20 mL vials, not in the dosing cartridges of a dosing instrument; the cell must open and close them.. assumes: The powder vials are the same 20 mL vial and closure as the sample vials (28 x 61 mm, same neck).. conditions: Batch with 3 powder vials.. measured by: Follow the powder vials and their caps through the batch.
- R10: why: Fixes the footprint and height of the whole cell.. assumes: Frame: x along the 1500 mm width, y from the back wall (0) to the front edge (0.9).. conditions: Envelopes of all modules, including the ends of every motion.. measured by: Place the footprints in the frame (x 0 to 1.5, y 0 back wall to 0.9 front) and test containment, overlap and height.
- R11: why: Hard cost limit; the high estimates of the new modules are added.. conditions: High ends of the cost ranges.. measured by: Sum the high estimates of the modules.
- R12: why: Supply limit of the bench outlet.. conditions: Highest power drawn at one time.. measured by: Sum the modules' power_w (or the plan in power_plan).
- R13: why: Pneumatic actuators may use the air; nothing may need vacuum or gas.. assumes: The air line delivers at least 30 L/min free air at 0.6 MPa for the small cylinders (U08).. conditions: Design review.. measured by: A person compares the air users and pressures with the line.
- R14: why: Fixes the working atmosphere; ethanol vapour control is by design (small volumes, short open time), not by a hood.. conditions: Design review.. measured by: A person checks that each device is specified for 20 to 25 C room air without extraction.
- R15: why: Ethanol flash point about 13 C; the open time and the distance to motors, heaters and switches are what the design controls.. assumes: No step uses heating.. conditions: Planned operations and component places.. measured by: Read the open window from the operation order; check distances of components in the layout.
- R16: why: Spills would contaminate later vials and could reach live parts.. conditions: Design review of the CAD.. measured by: A person looks at the trays, lips and the position of electrical parts.
- R17: why: A residue of one powder in the next solution would change its composition.. conditions: One batch of 4 vials.. measured by: Follow the boat and cap items: each boat is used for one vial and then goes to waste; each cap returns to its own vial.
- R18: why: Protects the operator from the moving arm and actuators.. conditions: Design review.. measured by: A person looks at the place of the stop and the loading places.
- R19: why: No disposal path other than containers the operator removes after the batch.. conditions: One batch.. measured by: Follow the used boats to the waste seats and check that the waste bin and bottle exist in a module.
- R20: why: The torque must hold the liner against the glass without breaking the cap or the glass; no value came from a source found (U04).. assumes: Proposal 1.0 N*m (about 9 in-lb) for a 22-400 phenolic cap with a PTFE or PE liner; an estimate (U04).; Taken as `result`: the request leaves the way (value or method) to the design.. conditions: The module's `requires`.. measured by: The chuck's torque range and the vial clamp's holding force against the reaction torque are compared in the CAD record.
- R21: why: The stirring has to stop on a measurable condition, not on a fixed time alone.. assumes: Solutions are colourless and clear when dissolved; the powders are white crystalline solids.; Taken as `result`: the request leaves the way (value or method) to the design.. conditions: Stirring operations with their repeat.. measured by: Check that a reading operation decides the repeat and that the repeat has a maximum.
- R22: why: The arm is the carrier; modules may move items inside themselves only.. conditions: Batch replayed with the arm model.. measured by: Plan every way of the arm between seats; check reach and collisions.
- R23: why: Limits where a person may act.. assumes: Weighing boats and the closed boat tray are consumables set up before a batch like the powder (U05).. conditions: Planned operations.. measured by: No operation names `operator`.
- R24: why: No cycle time is fixed; 2 h is the limit for 4 vials.. conditions: Batch replayed with durations and the repeats at their expected rounds.. measured by: Time of the whole replayed batch.
- R25: why: Fewer modules mean less cost and fewer interfaces.. conditions: Design review.. measured by: A person reads the module list and the merged functions.
- R26: why: Keeps made parts to what a workshop can do.. conditions: Review of the CAD.. measured by: A person looks at each made part.
- R27: why: The design provides interfaces (serial, I/O) and does not write the control.. conditions: Design review.. measured by: A person looks at the connections list.

## Open values

Values nobody has fixed. What rests on one is not counted as met; a value taken for now is an assumption until the one named decides it.

| id | what | needed for | taken as | decides | touches | critical |
|---|---|---|---|---|---|---|
| U01 | The batch list: which powder and which target mass (0.10 to 1.50 g) each of the 4 vials gets. | dose range of the doser, number of stock-vial changes, run time | vial 1 citric acid 0.50 g, vial 2 benzoic acid 1.00 g, vial 3 methylparaben 0.10 g, vial 4 citric acid 1.50 g (all three powders and both ends of the range appear) | person | M03, R03, R24 |  |
| U02 | Pouring and flow behaviour of the three powders from a 20 mL vial (angle of repose, bridging, static) and whether a tilt-and-tap doser reaches +/-2 mg at 0.10 g. | choice of the powder doser and its final tap step | tilt-and-tap with balance feedback reaches the tolerance for crystalline powders; to be tested | test | M03, R03, R04 | yes |
| U03 | Neck finish and size of the vial caps (22-400 assumed), cap diameter and height, and whether the cap has a liner. | chuck jaws, vial clamp, cap seats, capping torque | 22-400 phenolic cap, 29 mm outer diameter, 14 mm high, sitting 10 mm over the neck (capped height 65 mm) | person | M02, R01, R05, R20 | yes |
| U04 | Closing torque that makes the capped vial leak-tight against ethanol while stirring and that the cap and liner stand. | torque range of the chuck motor and force of the vial clamp | 1.0 N*m (about 9 in-lb) target, range 0.5 to 1.5 N*m; no source found | test | M02, R05, R20 | yes |
| U05 | Whether the operator may load disposable weighing boats (a consumable) and the closed boat tray before a batch like the powder; the request lists vials, powder and solvent only. | the way a clean weighing vessel is provided for each vial | yes, boats are consumables loaded before a batch | person | M03, R17, R23 | yes |
| U06 | Whether the draft shield of the chosen analytical balance can have a top aperture of at least 115 x 45 mm (for the gripper fingers) and a side opening for the doser, and whether an automatic-door version with an open interface exists for the model. | balance model and the made draft-shield parts | the balance is fitted with a motorised sliding top panel and a side door made for this cell (custom parts on a bare weighing cell or an automatic-door model) | supplier | M03, R03, R22 | yes |
| U07 | Size and mass of the weighing boat (disposable, with a pouring spout) and the inner diameter of the vial mouth the spout is held over. | boat seats, finger relief, tilter geometry | boat 50 x 40 x 10 mm with a 10 mm wide spout, 1.2 g; mouth of the vial 17.5 mm inside | supplier | M02, M03, R04 |  |
| U08 | Flow and quality of the bench air line (0.6 MPa dry air). | size of the pneumatic clamp, jaws and lid cylinders | at least 30 L/min free air; all pneumatic users run at 0.5 MPa after a regulator | person | M02, M03, R13 |  |
| U09 | Geometry of the storage rack (one place per vial): pitch and place of its 4 places. | rack seats and the room for the gripper fingers | a row of 4 places along x with a pitch of 75 mm, each place a round pocket 30 mm wide and 10 mm deep | person | M01, R07, R08 |  |
| U10 | The time the powders need to dissolve by vortexing and the reading that separates dissolved from undissolved (two-beam transmission ratio). | rounds and time of the stirring, threshold of the optical check | rounds of 60 s at 1500 rpm, at most 8 rounds, 2 expected; reading ratio >= 0.97 of the clear solvent | test | M04, R06, R21, R24 | yes |

## Functions and candidates

What must happen to the items, and for each the ways that were looked at before anything was designed. stands: kept = nothing speaks against it; open = something about it is not decided; needs_person = it would change the request; dropped = it does not meet a must requirement.

| function | from | candidate | principle | applies when | rests on | sources | stands | why |
|---|---|---|---|---|---|---|---|---|
| F01 Take the screw cap off a 20 mL vial and screw it back on to a set torque, keeping the cap for its own vial | R01, R05, R09, R20, R15, R17 | F01-A Arm wrist twist at a fixed vial holder | The xArm gripper grips the cap and turns it with joint 6 while the vial stands in a fixed holder; the cap is set down on a seat. | xArm 6 gripper (opens 0 to 84 mm, 30 N); vial holder that takes the reaction torque | U03, U04 |  | dropped | does not meet R20: The gripper holds with 30 N (robot.json); friction on a 29 mm cap gives about 0.8 x 30 N x 0.0145 m = 0.35 N*m at most, below the proposed 1.0 N*m, and the torque is not metered. |
| F01 Take the screw cap off a 20 mL vial and screw it back on to a set torque, keeping the cap for its own vial | R01, R05, R09, R20, R15, R17 | F01-B Chuck station: vial clamp, torque-controlled spinning cap chuck, cap seats | A pneumatic clamp holds the vial in a nest against the reaction torque; a 3-jaw chuck on a servo with a torque sensor grips the cap sides, unscrews it, lifts it and holds it (or sets it on a cap seat); the capping runs the same way in reverse until the set torque is reached. | 22-400 type cap on a 28 mm vial (U03); compressed air 0.5 MPa | U03, U04 | E05 | kept |  |
| F01 Take the screw cap off a 20 mL vial and screw it back on to a set torque, keeping the cap for its own vial | R01, R05, R09, R20, R15, R17 | F01-C Commercial automatic screw-cap decapper (PAL DeCapper class) | A bought decapper holds the vial and opens and closes screw caps with a defined torque. | 20 mL screw-cap vials; autosampler interface | U03 | E05 | open | not decided for R01: Handles 2, 10 and 20 mL screw-cap vials (E05) but does not say how the removed cap is kept for the same vial.; not decided for R20: Defined torque, no value given (E05).; not decided for R22: Built for an autosampler; whether the arm can load it is not known.; not decided for R11: No price found.; not decided for R05: Defined torque for leak-free closing (E05) but no value or range.; not decided for R09: Powder vials need a place for their caps; not described.; not decided for R15: Internal drive position not known.; not decided for R17: Cap handling not described. |
| F02 Deliver 10.0 mL of ethanol into the open vial | R02, R15, R16, R19, R13 | F02-A Syringe pump with fixed nozzle | A 10 mL syringe on a valve is filled from a closed reservoir and emptied by one full stroke through a PTFE line to a fixed nozzle above the vial; the pump's valve also lets it prime into a waste bottle. | ethanol at 20 to 25 C; 24 V DC; RS-232/RS-485 |  | E04 | kept |  |
| F02 Deliver 10.0 mL of ethanol into the open vial | R02, R15, R16, R19, R13 | F02-B Timed peristaltic pump | A peristaltic pump runs for a set time at a calibrated flow through a nozzle. | ethanol-resistant tubing |  |  | open | not decided for R02: Flow drifts with tube wear and ethanol swelling; +/-1 % without feedback is not shown.; not decided for R15: Tube material for ethanol (silicone swells) not chosen.; not decided for R19: Priming waste would be needed on each change of tube. |
| F02 Deliver 10.0 mL of ethanol into the open vial | R02, R15, R16, R19, R13 | F02-C Pump with gravimetric stop on the balance | The open vial stands on the analytical balance while a pump fills it until the balance shows 7.89 g more; the volume is the mass divided by the density. | balance with accessible chamber |  | E03 | open | not decided for R15: An open ethanol vial would be carried to the balance and back by the arm; spill and vapour risk not assessed.; not decided for R24: Two extra carries and door cycles per vial.; not decided for R16: A carried open vial can drip on the way. |
| F03 Weigh out a target mass (0.10 to 1.50 g) of powder from its 20 mL vial into a vessel and record the mass | R03, R09, R17, R22, R24, R16 | F03-A Tilt-and-tap doser over an analytical balance | The opened powder vial stands in a tilting cradle with a small vibrator beside the balance; the cradle puts its mouth over a boat on the balance pan and tilts to just below the powder's angle of repose, and short taps release small amounts; the balance reading after each tap closes a loop until the target is reached. | analytical balance 0.1 mg or better (E03); opened powder vial in a cradle; free-flowing crystalline powder | U02, U06 | E01, E03 | open | not decided for R03: Closed-loop gravimetric dosing reaches +/-2 mg in 80 % of trials for other powders and a valve hand (E01); the tilt-and-tap doser with these three powders at 0.10 g is untested (U02). |
| F03 Weigh out a target mass (0.10 to 1.50 g) of powder from its 20 mL vial into a vessel and record the mass | R03, R09, R17, R22, R24, R16 | F03-B Arm-held tilt and shake over the boat | The arm holds the opened powder vial by its side, puts the mouth over the boat on the pan, tilts it and shakes it by small wrist motions while the balance feeds back. | side grip with room beside the vial | U02, U06 | E01 | open | not decided for R03: No evidence for this accuracy from a vial held by a gripper; the gripper body does not fit the chamber.; not decided for R24: Arm busy for the whole dosing; time not estimated.; not decided for R16: The vial is held tilted by a gripper inside the balance opening; strays not controlled. |
| F03 Weigh out a target mass (0.10 to 1.50 g) of powder from its 20 mL vial into a vessel and record the mass | R03, R09, R17, R22, R24, R16 | F03-C Spatula scooping by the arm | The arm holds a spatula per powder and scoops from the opened vial into the boat, correcting by single scoops against the balance reading. | 3 spatulas, a holder | U02 | E02 | open | not decided for R03: A dual-arm robot reaches an accuracy as low as 2 mg with spatulas (E02, abstract only).; not decided for R24: Up to 30 scoops for 1.5 g.; not decided for R22: One arm would have to pick up and put down the spatulas; the gripper's pads and the spatula handle are not matched.; not decided for R16: Scooping from a 20 mL vial throws powder when the spatula is pulled out. |
| F03 Weigh out a target mass (0.10 to 1.50 g) of powder from its 20 mL vial into a vessel and record the mass | R03, R09, R17, R22, R24, R16 | F03-D Gravimetric dosing instrument with dosing heads (Quantos class) | A bench dosing instrument doses from a dosing head that holds the powder, with balance feedback. | dosing head per powder |  | E07 | dropped | does not meet R09: The powder must be poured out of its vial into a dosing head (its own container) before use (E07 5.3.2); the request has the powder in a capped 20 mL vial loaded by the operator.; does not meet R23: The refill of the heads would be manual work the request does not allow. |
| F04 Put all of the weighed powder into the vial that holds the solvent | R04, R16, R17, R22, R19 | F04-A Boat tilter at the vial nest | The arm sets the boat in a servo-driven tilting cradle next to the vial nest; the cradle turns the boat about 120 degrees so the spout points down over the vial mouth with the whole boat kept above the vial rim (it never touches the vial), taps it, and turns it back; the arm then takes the boat to the balance, which weighs the residue. | boat whose spout can be held over the 17.5 mm vial mouth with the whole boat above the vial rim (U07) | U07 | E03 | kept |  |
| F04 Put all of the weighed powder into the vial that holds the solvent | R04, R16, R17, R22, R19 | F04-B Arm side-grip pour | The arm takes the boat from a regrip seat with a side grip, tilts it over the vial mouth and returns it. | regrip seat outside the balance | U07 | E03 | open | not decided for R04: A side grip needs free room beside the boat for the gripper body (about 150 mm along); the pan is inside a 160 x 137 mm chamber (E03), so a regrip seat and four more carries per vial are needed; pour accuracy not shown.; not decided for R16: No tray geometry yet for a tilted held boat. |
| F04 Put all of the weighed powder into the vial that holds the solvent | R04, R16, R17, R22, R19 | F04-C Weigh the powder directly into the sample vial | The open sample vial with the solvent stands on the balance and the doser dispenses the powder into it; the mass is the gain. | vial in the balance chamber |  | E03 | needs_person | it changes the way the request writes: Weighing and adding become one step and no weighing vessel exists: the request lists powder weighing and powder addition as two steps.; it does R04, R03, R09 as one step, which the request writes as separate steps; R04, R03, R09 are bound as the request writes; only the person can allow that |
| F05 Provide a clean weighing vessel for each vial and dispose of it with its residue | R17, R19, R23 | F05-A Disposable weighing boat from a magazine to a closed bin | Antistatic boats stand in a magazine with one place per vial; each is used for one vial and put into a closed waste bin with a motor-driven lid. | boats loaded before the batch | U05, U07 |  | open | not decided for R23: The operator loads boats before a batch like powder and solvent; the request lists vials, powder and solvent (U05). |
| F05 Provide a clean weighing vessel for each vial and dispose of it with its residue | R17, R19, R23 | F05-B Reusable vessel cleaned between vials | One vessel is rinsed with ethanol and blown dry by air between vials; the rinse goes to a closed bottle. | rinse line, air blow-off | U07 |  | open | not decided for R17: Cleaning efficiency between powders unknown; a film of one powder could reach the next vial. |
| F06 Move vials and boats between the places of the cell (the request fixes the way: UFACTORY xArm 6 robot arm with a two-finger electric gripper. It is the only device that moves vials between modules.) | R22, R08, R07, R23 | F06-A UFACTORY xArm 6 with its two-finger gripper | The arm picks an item from above with its gripper and sets it on a seat. | gripper opens 0 to 84 mm |  |  | kept |  |
| F07 Agitate the closed vial until the powder is dissolved | R06, R24, R15, R22, R17 | F07-A Vortex orbital mixer with a vial holder | A vortex mixer drives a holder with an orbital motion (orbit about 4.5 mm, up to 3000 rpm); the clamped capped vial is agitated in rounds at 1500 rpm. | capped vial; holder clamps the vial against the orbital motion | U10 |  | kept |  |
| F07 Agitate the closed vial until the powder is dissolved | R06, R24, R15, R22, R17 | F07-B Arm shaking | The arm holds the capped vial in its gripper and shakes it by fast small wrist or joint motions. | gripper holds the vial for minutes | U10 |  | open | not decided for R06: Shaking amplitude and duration for dissolving 1.5 g in 10 mL by an arm are not shown; the arm is busy for the whole time.; not decided for R24: Arm busy: all vials in sequence. |
| F07 Agitate the closed vial until the powder is dissolved | R06, R24, R15, R22, R17 | F07-C Magnetic stir bar in each vial | A stir bar in the vial is driven by a magnetic stirrer under the vial. | stir bar in the vial |  |  | needs_person | it changes the way the request writes: A stir bar is put into each vial and the vials no longer arrive empty.; only the person can allow that |
| F08 Decide whether the powder in the closed vial is dissolved | R21, R06, R24 | F08-A Two-beam light transmission through the vial in the stirring holder | Two LED and photodiode pairs (red) look across the vial at 6 mm and 30 mm above the base while the vial is at rest; undissolved crystals settle and lower the lower beam, so the ratio of the two readings, not the absolute value, says dissolved when it reaches the threshold. | clear colourless solution; reading at rest within a few seconds of the stop | U10 | E06 | kept |  |
| F08 Decide whether the powder in the closed vial is dissolved | R21, R06, R24 | F08-B Camera image analysis of the vial | A camera with a backlight looks at the vial; brightness of a region against a reference decides, as in E06. | window in the holder; constant lighting | U10 | E06 | kept |  |
| F08 Decide whether the powder in the closed vial is dissolved | R21, R06, R24 | F08-C Fixed stirring time only | Stir for a fixed time chosen with margin and do not check. |  |  |  | dropped | does not meet R21: The request asks how to check that the powder is dissolved; a fixed time is no check. |
| F09 Supply power, compressed air and the emergency stop to the actuators and sensors | R12, R13, R18 | F09-A One shared control cabinet with 24 V supplies, drivers, relays, emergency stop and an air manifold | Mains 220 V comes to the cabinet; 24 V supplies, drivers and the emergency-stop relay stand in it; one regulator and manifold feed the cells' air. | 220 V 60 Hz single phase | U08 |  | kept |  |
| F10 Hold the sample vials and the powder vials at fixed places where the operator loads them and the arm reaches them (the request fixes the way: The vials arrive empty and capped in a storage rack with one place per vial; the finished vials go back into the same rack. Each powder is in a separate capped 20 mL glass vial, which the operator loads before a batch.) | R07, R08, R09, R23 | F10-A Rack plates at the front edge: a 4-place storage rack and a 3-place powder rack | Machined plates with locating pockets hold the storage rack and the powder vials on the front of two modules, in reach of the operator and of the arm. | rack geometry (U09) | U09 |  | kept |  |

- F01-A against R01: open [open]. Wrist turns of 1.5 to 2 turns are possible but the cap would have to be re-gripped; not shown.
- F01-A against R05: open [open]. Torque is not measured at joint 6; no closing control.
- F01-A against R20: no [estimate]. The gripper holds with 30 N (robot.json); friction on a 29 mm cap gives about 0.8 x 30 N x 0.0145 m = 0.35 N*m at most, below the proposed 1.0 N*m, and the torque is not metered.
- F01-A against R22: yes [estimate]. The arm is the carrier and does the turn itself.
- F01-A against R09: open [open]. Whether the same grip turns the cap of a powder vial reliably is not shown.
- F01-A against R15: yes [estimate]. No added motor near the vial; the arm is the same one that is anywhere in the cell.
- F01-A against R17: yes [estimate]. The cap is set on a seat of its own vial.
- F01-B against R01: yes [estimate] [E05]. A chuck that grips the cap on its sides and turns it continuously removes a 22-400 cap; decappers of this kind exist for 20 mL vials (E05).
- F01-B against R05: yes [estimate] [E05]. Capping to a torque set by motor current and a reaction-torque sensor is how the capper of E05 gets leak-free closing; here the value is ours.
- F01-B against R20: yes [estimate]. A servo with a gearhead gives 0.5 to 2 N*m at the chuck; the clamp (3 pads, 150 N) holds the vial against 1.0 N*m: 1.0 / 0.014 m = 71 N tangential, 71 / 0.6 = 119 N normal.
- F01-B against R09: yes [estimate]. The same chuck serves sample and powder vials (same neck, assumed) and parks caps on cap seats.
- F01-B against R15: yes [estimate]. Motors sit on the column 0.25 m or more from the open vial; air-driven clamp and jaws.
- F01-B against R17: yes [estimate]. Each cap goes back to its own vial; the chuck touches only caps.
- F01-B against R22: yes [estimate]. The chuck moves only caps; the arm moves the vials.
- F01-B against R11: yes [estimate]. Parts about US$ 6,000 to 9,000 (servo, gearhead, torque sensor, pneumatics, plate).
- F01-C against R01: open [open]. Handles 2, 10 and 20 mL screw-cap vials (E05) but does not say how the removed cap is kept for the same vial.
- F01-C against R20: open [open]. Defined torque, no value given (E05).
- F01-C against R22: open [open]. Built for an autosampler; whether the arm can load it is not known.
- F01-C against R11: open [open]. No price found.
- F01-C against R05: open [open]. Defined torque for leak-free closing (E05) but no value or range.
- F01-C against R09: open [open]. Powder vials need a place for their caps; not described.
- F01-C against R15: open [open]. Internal drive position not known.
- F01-C against R17: open [open]. Cap handling not described.
- F02-A against R02: yes [estimate] [E04]. Cavro XLP 6000 gives <= 0.5 % accuracy at full stroke with water (E04); a full 10 mL stroke is the whole dose; ethanol is checked gravimetrically at set-up.
- F02-A against R15: yes [estimate] [E04]. FEP/PCTFE wetted parts, closed reservoir with vent filter, no heat.
- F02-A against R16: yes [estimate]. Nozzle above the vial with a drip tray under the nest; the pump body stands away.
- F02-A against R19: yes [estimate]. Priming and purge liquid go to a closed bottle.
- F02-A against R13: yes [estimate]. Needs no air.
- F02-A against R11: yes [estimate]. Pump, valve, syringe, tubing about US$ 3,500 to 5,000.
- F02-B against R02: open [open]. Flow drifts with tube wear and ethanol swelling; +/-1 % without feedback is not shown.
- F02-B against R15: open [open]. Tube material for ethanol (silicone swells) not chosen.
- F02-B against R19: open [open]. Priming waste would be needed on each change of tube.
- F02-B against R16: yes [estimate]. Nozzle above the vial with a drip tray.
- F02-B against R13: yes [estimate]. Needs no air.
- F02-C against R02: yes [estimate] [E03]. A 0.1 mg balance resolves the 0.079 g tolerance of 1 % easily (E03).
- F02-C against R15: open [open]. An open ethanol vial would be carried to the balance and back by the arm; spill and vapour risk not assessed.
- F02-C against R24: open [open]. Two extra carries and door cycles per vial.
- F02-C against R22: yes [estimate]. The arm carries the vial.
- F02-C against R16: open [open]. A carried open vial can drip on the way.
- F02-C against R19: yes [estimate]. Priming waste to a closed bottle.
- F02-C against R13: yes [estimate]. Needs no air.
- F03-A against R03: open [open]. Closed-loop gravimetric dosing reaches +/-2 mg in 80 % of trials for other powders and a valve hand (E01); the tilt-and-tap doser with these three powders at 0.10 g is untested (U02).
- F03-A against R09: yes [estimate]. Takes the opened 20 mL powder vial as it is, loaded by the arm into the cradle.
- F03-A against R17: yes [estimate]. Powder touches only the vial and a fresh boat.
- F03-A against R22: yes [estimate]. The arm loads the vial; the cradle tilts it.
- F03-A against R24: yes [estimate] [E01]. About 10 s per tap and read step (E01), at most 80 steps: below 15 min per vial in the worst case, 4 min expected.
- F03-A against R16: yes [estimate]. Pours into a boat inside the draft shield; a tray under the cradle holds strays.
- F03-A against R11: yes [estimate] [E03]. Balance about US$ 9,000 to 15,000, cradle parts about 2,000.
- F03-B against R03: open [open]. No evidence for this accuracy from a vial held by a gripper; the gripper body does not fit the chamber.
- F03-B against R22: yes [estimate]. The arm does it.
- F03-B against R24: open [open]. Arm busy for the whole dosing; time not estimated.
- F03-B against R09: yes [estimate]. Takes the opened powder vial as it is.
- F03-B against R17: yes [estimate]. Powder touches only the vial and a fresh boat.
- F03-B against R16: open [open]. The vial is held tilted by a gripper inside the balance opening; strays not controlled.
- F03-C against R03: open [open]. A dual-arm robot reaches an accuracy as low as 2 mg with spatulas (E02, abstract only).
- F03-C against R17: yes [estimate]. One spatula per powder never touches a sample vial.
- F03-C against R24: open [open]. Up to 30 scoops for 1.5 g.
- F03-C against R22: open [open]. One arm would have to pick up and put down the spatulas; the gripper's pads and the spatula handle are not matched.
- F03-C against R09: yes [estimate]. Scoops from the opened powder vial.
- F03-C against R16: open [open]. Scooping from a 20 mL vial throws powder when the spatula is pulled out.
- F03-D against R09: no [source] [E07]. The powder must be poured out of its vial into a dosing head (its own container) before use (E07 5.3.2); the request has the powder in a capped 20 mL vial loaded by the operator.
- F03-D against R23: no [source] [E07]. The refill of the heads would be manual work the request does not allow.
- F03-D against R03: yes [estimate]. Quantos-class heads dose with balance feedback to well below 1 mg minimum weights (E07).
- F03-D against R17: yes [estimate]. One head per powder.
- F03-D against R22: open [open]. Loading a head is manual.
- F03-D against R24: yes [estimate]. Dosing takes minutes.
- F03-D against R16: yes [estimate]. Dosing inside the instrument's chamber.
- F04-A against R04: yes [estimate] [E03]. The residue weighing on the 0.1 mg balance shows what is left; a repeat of pour, tap and weigh (3 rounds at most) reaches <= 1 mg; powder lost outside the vial is caught on the tray.
- F04-A against R16: yes [estimate]. Spout over the 17.5 mm mouth with the whole boat above the rim, no contact; catch tray with lip around the nest holds powder that misses.
- F04-A against R17: yes [estimate]. The boat is used for one vial and discarded.
- F04-A against R22: yes [estimate]. The arm carries boats; the tilter only turns them.
- F04-A against R19: yes [estimate]. Residue stays in the boat which goes to the closed bin.
- F04-B against R04: open [open]. A side grip needs free room beside the boat for the gripper body (about 150 mm along); the pan is inside a 160 x 137 mm chamber (E03), so a regrip seat and four more carries per vial are needed; pour accuracy not shown.
- F04-B against R22: yes [estimate]. The arm does it.
- F04-B against R16: open [open]. No tray geometry yet for a tilted held boat.
- F04-B against R17: yes [estimate]. The boat is used for one vial.
- F04-B against R19: yes [estimate]. Residue stays in the boat.
- F04-C against R04: yes [estimate]. Nothing is carried over from a boat.
- F04-C against R15: open [open]. The open ethanol vial stands in the balance for the whole dosing time.
- F04-C against R16: open [open]. No boat to carry; the open vial stands on the pan.
- F04-C against R17: yes [estimate]. No vessel.
- F04-C against R22: yes [estimate]. The arm carries the vial.
- F04-C against R19: yes [estimate]. No boat waste.
- F04-C against R03: open [open]. The mass of the powder is the gain of the vial; the accuracy of the doser is still U02.
- F04-C against R09: yes [estimate]. Takes the opened powder vial as it is.
- F04-C against R24: open [open]. The open vial occupies the balance for the dosing time.
- F04-C against R23: yes [estimate]. No boats to be loaded.
- F05-A against R17: yes [estimate]. A new boat per vial; no vessel touches two vials.
- F05-A against R19: yes [estimate]. Used boats with residue go to a closed bin the operator removes.
- F05-A against R23: open [open]. The operator loads boats before a batch like powder and solvent; the request lists vials, powder and solvent (U05).
- F05-B against R17: open [open]. Cleaning efficiency between powders unknown; a film of one powder could reach the next vial.
- F05-B against R19: yes [estimate]. Rinse liquid goes to a closed bottle.
- F05-B against R23: yes [estimate]. No consumable is needed.
- F06-A against R22: yes [estimate]. Named by the request; reach 700 mm, payload 5 kg (reference/ROBOTS.md).
- F06-A against R10: yes [estimate]. Base round 126 mm; the cell is laid out within 0.55 m of the base.
- F06-A against R12: yes [estimate]. About 200 W peak is taken for the arm and its controller; the arm is outside the budget.
- F06-A against R08: yes [estimate]. Moves each vial rack to nest to shaker and back.
- F06-A against R07: yes [estimate]. Returns the vial to its pocket.
- F06-A against R23: yes [estimate]. No operator action during a batch.
- F07-A against R06: yes [estimate]. Vortexing a closed vial is a standard way to dissolve a soluble crystalline solid in 10 mL; the powders dissolve in ethanol at all masses (request); times to be found (U10).
- F07-A against R24: yes [estimate]. Rounds of 60 s, at most 8: below 10 min per vial.
- F07-A against R15: yes [estimate]. The vial is closed; the motor is 0.3 m from the open positions; no heat.
- F07-A against R22: yes [estimate]. The arm only sets the vial in the holder.
- F07-A against R17: yes [estimate]. Nothing enters the vial.
- F07-A against R11: yes [estimate]. Mixer, holder and clamp about US$ 1,500 to 2,500.
- F07-B against R06: open [open]. Shaking amplitude and duration for dissolving 1.5 g in 10 mL by an arm are not shown; the arm is busy for the whole time.
- F07-B against R24: open [open]. Arm busy: all vials in sequence.
- F07-B against R22: yes [estimate]. The arm is the carrier.
- F07-B against R15: yes [estimate]. The vial is closed.
- F07-B against R17: yes [estimate]. Nothing enters the vial.
- F07-C against R06: yes [estimate]. A stir bar dissolves soluble solids well.
- F07-C against R17: open [open]. The bar would have to be put into each vial and taken out again, or stay in it.
- F07-C against R23: open [open]. The vials arrive empty; a bar in the vial is not part of the request.
- F07-C against R24: yes [estimate]. Stirring takes the same minutes.
- F07-C against R15: yes [estimate]. The vial is closed; the stirrer is under it.
- F07-C against R22: yes [estimate]. The arm sets the vial on the stirrer.
- F08-A against R21: yes [estimate] [E06]. Brightness or transmission against a solvent reference is used to judge dissolution of near-white solids in clear solvents (E06); the two-beam ratio makes the reference the same vial.
- F08-A against R24: yes [estimate]. A reading takes 5 s after each 60 s round.
- F08-A against R06: yes [estimate]. Stops the stirring on the reading.
- F08-B against R21: yes [estimate] [E06]. Shown on HPLC vials with a stir bar (E06); needs a view window and an algorithm.
- F08-B against R24: yes [estimate]. An image takes under 5 s.
- F08-B against R06: yes [estimate]. Stops the stirring on the image.
- F08-C against R21: no [estimate]. The request asks how to check that the powder is dissolved; a fixed time is no check.
- F08-C against R06: yes [estimate]. A fixed time can stir.
- F08-C against R24: yes [estimate]. The time is fixed.
- F09-A against R12: yes [estimate]. Total about 1.6 kW peak, below 3.0 kW (see power plan).
- F09-A against R13: yes [estimate]. Regulator to 0.5 MPa from the 0.6 MPa line.
- F09-A against R18: yes [estimate]. The stop button is on the front face of the cabinet at the front edge.
- F10-A against R07: yes [estimate]. Each vial has its own pocket and is returned to it.
- F10-A against R08: yes [estimate]. Four places for 4 vials.
- F10-A against R09: yes [estimate]. Three places for the 3 powders.
- F10-A against R23: yes [estimate]. Loaded and unloaded by the operator at the front while the system is stopped.

## Combinations

5 combinations were examined (the candidates that stand allow 288), each on the requirements no single function carries, the order of the steps, the hand-over of the items, the interfaces and what is shared. A finding without grounds stays open; it is not counted as met.

The centre takes for every function the candidate that stands with the fewest open points: F01-B, F02-A, F03-A, F04-A, F05-A, F06-A, F07-A, F08-A, F09-A, F10-A. Picks each combination changes of it: K01 0, K02 2, K03 2, K04 1, K05 3.

| id | name | takes | state | found | verdict | why |
|---|---|---|---|---|---|---|
| K01 | Chuck station, syringe pump, tilt-and-tap doser, boat tilter, vortex mixer with two-beam check | F01-B, F02-A, F03-A, F04-A, F05-A, F06-A, F07-A, F08-A, F09-A, F10-A | open | requirements: ok (Cost about US$ 30,000 to 49,000 for the new modules (balance station 15,000 to 24,000, capping station with pump 9,000 to 14,000, mixer station 2,000 to 3,800, cabinet 3,000 to 6,000, base plate and racks under 1,200) against 75,000; peak power about 0.9 kW with the arm against 3.0 kW; four modules and the cabinet stand inside 1.5 x 0.9 m (layout step); ethanol meets no heat source; trays and a closed bin and bottle take the waste.); order: ok (The steps run in the order written: uncap, 10.0 mL ethanol, weigh into a boat, pour the boat into the vial, cap, stir, return. The vial is open from uncapping to capping, which includes the dosing time (about 4 min expected, 15 min worst); that is how the request orders it (as_written).); handover: ok (Vial: capped rack -> clamped in the nest, uncapped, filled, boat poured in, capped by the same chuck -> arm to the mixer, closed -> back to its pocket. Cap: on the vial -> chuck -> on the vial. Boat: magazine -> pan (empty) -> pan (powder, weighed) -> tilter -> pan (residue weighed) -> bin; states connect at every place.); interface: open (Needs the draft shield of the balance to take the gripper fingers (>= 115 x 45 mm aperture) and a side opening for the doser (U06), and the arm to reach every seat from the base (checked in the layout step); the boat spout must fit the vial mouth (U07).); shared: ok (The balance serves the dose and the residue weighing one after the other; the chuck serves powder vials at the start and end of the batch and sample vials in between, never two at once; the arm is used one operation at a time.) | recommended | The only combination whose picks do not break a requirement, a size or the order written: the boat leaves the draft shield by a top grip, the pour is done by the module and not by the arm, and the stirring happens away from the arm. |
| K02 | As K01 but the arm shakes the vial and a camera judges dissolution | F01-B, F02-A, F03-A, F04-A, F05-A, F06-A, F07-B, F08-B, F09-A, F10-A | infeasible | requirements: ok (Saves the mixer (about US$ 2,000 and 20 W); the rack and a camera still need a plate and a window; no new module is saved.); order: ok (Same order as K01; the shaking is done by the arm at a free place.); handover: ok (The vial stays closed and gripped by the arm during shaking; it is set back on its place.); interface: open (A 30 N gripper holding a 25 g vial through minutes of shaking, and a camera with constant lighting and an algorithm (control software is out of scope), are not shown.); shared: conflict (The arm is the only carrier and would be held by each vial for the stirring time; the whole batch is serial, so the time grows by all stirring rounds (up to 8 min x 4) without any other benefit.) | rejected | Ties the single carrier to each vial through every stirring round and saves no module; the shared-use check conflicts. |
| K03 | Arm doses from the stock vial and pours the boat with a side grip (no cradle, no tilter) | F01-B, F02-A, F03-B, F04-B, F05-A, F06-A, F07-A, F08-A, F09-A, F10-A | infeasible | requirements: ok (Saves the cradle and tilter (about US$ 3,000 to 4,000).); order: ok (Same order as K01 with more arm carries.); handover: ok (The boat needs a regrip seat outside the balance for the side grip, and the stock vial is held tilted by the arm.); interface: conflict (A side grip puts the gripper body (about 145 + 0.45 w mm long by 77 mm, ROBOTS.md) beside the item; the boat and the vial mouth are inside a 160 x 137 mm chamber (E03), where the body does not fit.); shared: open (The arm would be tied to the balance for the whole dosing.) | rejected | The gripper body does not fit the draft shield chamber for a side grip pour or a held tilt; the interface check conflicts. |
| K04 | As K01 with a camera for the dissolution check | F01-B, F02-A, F03-A, F04-A, F05-A, F06-A, F07-A, F08-B, F09-A, F10-A | open | requirements: ok (Camera and light about US$ 300 to 800; the same modules as K01.); order: ok (The picture is taken after each round, as the reading is in K01.); handover: ok (The vial stays in the holder.); interface: open (Needs a window in the holder, constant lighting and a vision routine (control software is out of scope); E06 reports glare and wall deposits disturb it.); shared: ok (The camera looks at the holder of the mixer only.) | alternative | Take it when the vial holder cannot carry two LED/photodiode pairs, or when the person prefers an image to be stored with each vial; it is K01 with one pick changed. |
| K05 | Weigh the powder straight into the sample vial on the balance (steps 3 and 4 as one) | F01-B, F02-A, F04-C, F06-A, F07-A, F08-A, F09-A, F10-A | infeasible | requirements: ok (Saves the boats, the tilter, the waste bin and about 8 carries per vial.); order: conflict (The request writes weighing (step 3) and addition (step 4) as separate steps bound as written; this does both at once and has no weighing vessel; it is the person's to allow.); handover: open (The open vial with ethanol stands on the pan for the whole dosing time, then goes to the chuck.); interface: open (Same balance and aperture question as K01 (U06).); shared: ok (The balance is used by one vial at a time.) | rejected | Merges the written steps 3 and 4 and drops the weighing vessel; only the person can allow it, and the order check conflicts. It would remove the boats, tilter and bin if allowed. |

## Selection

Recommended: K01. K01 is the combination examined that breaks no requirement: the arm only carries vials and boats, the module does the cap work, the pour and the stirring, and the boat is moved by a top grip that fits the balance opening. It differs from the nearest alternative K04 in one pick (a two-beam reading instead of a camera), which is cheaper and needs no vision routine. It is the one preferred among the combinations examined here, on the criteria below; nothing says that it is the best possible.

| criterion | from | K01 | K04 |
|---|---|---|---|
| Accuracy of volume, mass and transfer | R02, R03, R04 | Volume +/-0.5 % at full stroke (water) by the 10 mL syringe pump; mass: a 0.1 mg balance with feedback, +/-2 mg at 0.10 g is untested (U02); residue check <= 1 mg on the same balance. [estimate] [E01, E03, E04] | As K01; the dissolved/undissolved decision rests on an image and a vision routine, with glare and wall deposits as failure modes (E06). [estimate] [E06] |
| Number of new modules and mechanisms | R25 | Arm with its rack deck, chuck/solvent station, balance/doser station, mixer station and the cabinet; three new process modules and the cabinet. [estimate] | Same modules as K01, plus a camera and a window in the holder. [estimate] |
| Cost against the budget limit | R11 | About US$ 30,000 to 48,000 for the new modules against 75,000. [estimate] | About US$ 300 to 800 more than K01 for camera and light, less the two LED and photodiode pairs. [estimate] |
| Time of one batch against 2 h | R24 | About 9 min per vial and 6 min to open and close the powder vials: about 45 min per batch against 120 min with the expected rounds; with every repeat at its maximum (80 pulses, 3 pours, 8 stirring rounds) about 25 min per vial, 105 min per batch. [estimate] | Same as K01 (an image per round takes seconds). [estimate] |
| Open values the choice rests on | Every critical open value under a pick decides how much of the design stands on a guess. | Open: doser accuracy (U02), balance aperture (U06), torque (U04), dissolution reading (U10), boats as consumables (U05). [open] | One more open value than K01: image threshold and lighting; control software is out of scope. [open] |
| Ethanol and spill safety | R15, R16, R17, R19 | Closed vial during stirring; open window is uncapping to capping (about 8 min per vial); no heat; trays under every pour; closed bin and bottle. [estimate] | Same as K01. [estimate] |

What would change the recommendation

- U02: if A test of the tilt-and-tap doser with the three powders misses +/-2 mg at 0.10 g: look at the recommendation again
- U03: if The caps are not 22-400 or have a different outside diameter or height: look at the recommendation again
- U04: if A leak test shows the proposed 1.0 N*m does not seal, or the cap or liner cracks below 1.5 N*m: look at the recommendation again
- U05: if The person does not allow boats and the bin to be loaded by the operator: turn to K05
- U06: if The supplier cannot give a top aperture of 115 x 45 mm and a side opening for the balance: look at the recommendation again
- U10: if Vortexing does not dissolve 1.5 g of the powders in 8 rounds of 60 s, or the two-beam ratio does not separate the states: turn to K04

Left to confirm

- unknown U03: U03: Neck finish and size of the vial caps (22-400 assumed), cap diameter and height, and whether the cap has a liner.; needed for chuck jaws, vial clamp, cap seats, capping torque; taken as 22-400 phenolic cap, 29 mm outer diameter, 14 mm high, sitting 10 mm over the neck (capped height 65 mm) for now; person decides; a device choice or a main dimension hangs on it
- unknown U04: U04: Closing torque that makes the capped vial leak-tight against ethanol while stirring and that the cap and liner stand.; needed for torque range of the chuck motor and force of the vial clamp; taken as 1.0 N*m (about 9 in-lb) target, range 0.5 to 1.5 N*m; no source found for now; test decides; a device choice or a main dimension hangs on it
- candidate F03-A: not decided for R03: Closed-loop gravimetric dosing reaches +/-2 mg in 80 % of trials for other powders and a valve hand (E01); the tilt-and-tap doser with these three powders at 0.10 g is untested (U02).
- unknown U02: U02: Pouring and flow behaviour of the three powders from a 20 mL vial (angle of repose, bridging, static) and whether a tilt-and-tap doser reaches +/-2 mg at 0.10 g.; needed for choice of the powder doser and its final tap step; taken as tilt-and-tap with balance feedback reaches the tolerance for crystalline powders; to be tested for now; test decides; a device choice or a main dimension hangs on it
- unknown U06: U06: Whether the draft shield of the chosen analytical balance can have a top aperture of at least 115 x 45 mm (for the gripper fingers) and a side opening for the doser, and whether an automatic-door version with an open interface exists for the model.; needed for balance model and the made draft-shield parts; taken as the balance is fitted with a motorised sliding top panel and a side door made for this cell (custom parts on a bare weighing cell or an automatic-door model) for now; supplier decides; a device choice or a main dimension hangs on it
- unknown U07: U07: Size and mass of the weighing boat (disposable, with a pouring spout) and the inner diameter of the vial mouth the spout is held over.; needed for boat seats, finger relief, tilter geometry; taken as boat 50 x 40 x 10 mm with a 10 mm wide spout, 1.2 g; mouth of the vial 17.5 mm inside for now; supplier decides
- candidate F05-A: not decided for R23: The operator loads boats before a batch like powder and solvent; the request lists vials, powder and solvent (U05).
- unknown U05: U05: Whether the operator may load disposable weighing boats (a consumable) and the closed boat tray before a batch like the powder; the request lists vials, powder and solvent only.; needed for the way a clean weighing vessel is provided for each vial; taken as yes, boats are consumables loaded before a batch for now; person decides; a device choice or a main dimension hangs on it
- unknown U10: U10: The time the powders need to dissolve by vortexing and the reading that separates dissolved from undissolved (two-beam transmission ratio).; needed for rounds and time of the stirring, threshold of the optical check; taken as rounds of 60 s at 1500 rpm, at most 8 rounds, 2 expected; reading ratio >= 0.97 of the clear solvent for now; test decides; a device choice or a main dimension hangs on it
- unknown U08: U08: Flow and quality of the bench air line (0.6 MPa dry air).; needed for size of the pneumatic clamp, jaws and lid cylinders; taken as at least 30 L/min free air; all pneumatic users run at 0.5 MPa after a regulator for now; person decides
- unknown U09: U09: Geometry of the storage rack (one place per vial): pitch and place of its 4 places.; needed for rack seats and the room for the gripper fingers; taken as a row of 4 places along x with a pitch of 75 mm, each place a round pocket 30 mm wide and 10 mm deep for now; person decides
- combination K01: interface: Needs the draft shield of the balance to take the gripper fingers (>= 115 x 45 mm aperture) and a side opening for the doser (U06), and the arm to reach every seat from the base (checked in the layout step); the boat spout must fit the vial mouth (U07).
- depends U02: if A test of the tilt-and-tap doser with the three powders misses +/-2 mg at 0.10 g: look at the recommendation again
- depends U03: if The caps are not 22-400 or have a different outside diameter or height: look at the recommendation again
- depends U04: if A leak test shows the proposed 1.0 N*m does not seal, or the cap or liner cracks below 1.5 N*m: look at the recommendation again
- depends U05: if The person does not allow boats and the bin to be loaded by the operator: turn to K05
- depends U06: if The supplier cannot give a top aperture of 115 x 45 mm and a side opening for the balance: look at the recommendation again
- depends U10: if Vortexing does not dissolve 1.5 g of the powders in 8 rounds of 60 s, or the two-beam ratio does not separate the states: turn to K04
- confirm: That the weighing boats (a disposable consumable) and the waste bin may be set up by the operator before a batch (U05).
- confirm: That the order written in the request (weigh after the solvent is in) may keep the vial open during the dosing, about 4 min expected; the alternative that weighs before uncapping would change step order.
- confirm: The batch list assumed here: citric acid 0.50 g, benzoic acid 1.00 g, methylparaben 0.10 g, citric acid 1.50 g (U01).
- confirm: The vial and cap type (28 x 61 mm, 22-400 cap) and the geometry of the storage rack (U03, U09).
- person F04-C: it changes the way the request writes: Weighing and adding become one step and no weighing vessel exists: the request lists powder weighing and powder addition as two steps.; it does R04, R03, R09 as one step, which the request writes as separate steps; R04, R03, R09 are bound as the request writes; only the person can allow that
- person F07-C: it changes the way the request writes: A stir bar is put into each vial and the vials no longer arrive empty.; only the person can allow that

Order of the work: the candidates were recorded (2026-11-26T21:16:50+09:00) and their combinations examined (2026-11-26T21:17:30+09:00) before any module was designed, and both are recorded as they stand now.

## Modules

| id | module | kind | CAD | purpose | requirements |
|---|---|---|---|---|---|
| M01 | xArm 6 robot arm with its base plate and the vial racks | existing | yes | Carries every vial and weighing boat between the places of the cell; nothing else moves items between modules. The deck in front of the arm holds the 4-place storage rack of the sample vials and the 3-place rack of the powder vials where the operator loads them. | R22, R10, R12, R18, R07, R08, R09, R23 |
| M02 | Capping, solvent and boat-pour station | new | yes | Opens and closes the sample vials and the powder vials, delivers 10.0 mL of ethanol into the open sample vial, and takes the powder from the weighing boat into the vial; the sample vial stays clamped in one nest from uncapping to capping. | R01, R02, R04, R05, R09, R15, R16, R17, R19, R20, R13, R22, R10, R14 |
| M03 | Powder dosing and weighing station | new | yes | Doses the target mass of one powder from its opened 20 mL vial into a fresh weighing boat on an analytical balance, records the mass, weighs the boat again after the pour, and keeps the boats (fresh and used) in a closed tray. | R03, R04, R09, R16, R17, R19, R23, R22, R24, R10, R13, R14 |
| M04 | Vortex mixer with a two-beam dissolution check | new | yes | Stirs the capped sample vial on an orbital mixer while two light beams across the vial tell whether the powder is dissolved; it stands behind the arm at the back wall, away from the balance and the open positions. | R06, R21, R15, R22, R24, R10, R14 |
| M05 | Shared control cabinet | new | yes | Holds every power and control part of the cell in one place at the front edge: supplies, drivers, the safety relay with the emergency stop, the valve manifold with the air regulator, the PLC and the xArm control box. | R12, R13, R18, R16, R25, R27, R14 |

## Models provided by their makers

- M01: ufactory_xarm6, base at x 0.75, y 0.34, z 0.02 m, turned 100 deg (used as provided, not drawn)

## Items and seats

- 20 mL glass sample vial (empty at the start) (hollow glass vial, open at the top, wall about 1.5 mm, floor about 2 mm) (I01): cylinder, diameter 28 mm, height 61 mm, 14 g
- Screw cap of a sample vial (I02): cylinder, diameter 29 mm, height 14 mm, 4 g
- 20 mL powder stock vial (citric acid, benzoic acid or methylparaben) (hollow glass vial, open at the top, wall about 1.5 mm, floor about 2 mm) (I03): cylinder, diameter 28 mm, height 61 mm, 22 g
- Screw cap of a powder vial (I04): cylinder, diameter 29 mm, height 14 mm, 4 g
- Disposable antistatic weighing boat with a spout (I05): box 50 x 40 x 10 mm, 1.2 g

| seat | in | what it is | item | x, y, z (m) | filled at the start |
|---|---|---|---|---|---|
| S20.1 | M01 | storage rack (sample vials) | I01 | 0.6375, 0.72, 0.01 | yes |
| S20.2 | M01 | storage rack (sample vials) | I01 | 0.7125, 0.72, 0.01 | yes |
| S20.3 | M01 | storage rack (sample vials) | I01 | 0.7875, 0.72, 0.01 | yes |
| S20.4 | M01 | storage rack (sample vials) | I01 | 0.8625, 0.72, 0.01 | yes |
| S21.1 | M01 | powder vial rack | I03 | 0.675, 0.62, 0.01 | yes |
| S21.2 | M01 | powder vial rack | I03 | 0.75, 0.62, 0.01 | yes |
| S21.3 | M01 | powder vial rack | I03 | 0.825, 0.62, 0.01 | yes |
| S01 | M02 | vial nest | I01 | 0.37, 0.38, 0.025 |  |
| S07 | M02 | vial nest (powder vial) | I03 | 0.37, 0.38, 0.025 |  |
| S02 | M02 | cap held by the chuck at the park position | I02 | 0.07, 0.38, 0.135 |  |
| S03 | M02 | cap seat 1 (powder vial 1) | I04 | 0.295, 0.25, 0.021 |  |
| S04 | M02 | cap seat 2 (powder vial 2) | I04 | 0.194, 0.232, 0.021 |  |
| S05 | M02 | cap seat 3 (powder vial 3) | I04 | 0.105, 0.284, 0.021 |  |
| S06 | M02 | boat cradle of the tilter (retracted) | I05 | 0.37, 0.5, 0.115 |  |
| S10.1 | M03 | boat tray (fresh boats, then the used ones) | I05 | 1.02, 0.45, 0.041 | yes |
| S10.2 | M03 | boat tray (fresh boats, then the used ones) | I05 | 1.02, 0.525, 0.041 | yes |
| S10.3 | M03 | boat tray (fresh boats, then the used ones) | I05 | 1.02, 0.6, 0.041 | yes |
| S10.4 | M03 | boat tray (fresh boats, then the used ones) | I05 | 1.02, 0.675, 0.041 | yes |
| S11 | M03 | boat seat on the balance pedestal | I05 | 1.24, 0.27, 0.32 |  |
| S12 | M03 | powder vial in the doser cradle | I03 | 1.06, 0.27, 0.405 |  |
| S22 | M04 | mixer holder | I01 | 0.75, 0.125, 0.083 |  |
| S30.1 | on I01.1 | cap on the sample vial | I02 | 0, 0, 51 mm from its bottom, locked on it | yes |
| S30.2 | on I01.2 | cap on the sample vial | I02 | 0, 0, 51 mm from its bottom, locked on it | yes |
| S30.3 | on I01.3 | cap on the sample vial | I02 | 0, 0, 51 mm from its bottom, locked on it | yes |
| S30.4 | on I01.4 | cap on the sample vial | I02 | 0, 0, 51 mm from its bottom, locked on it | yes |
| S31.1 | on I03.1 | cap on the powder vial | I04 | 0, 0, 51 mm from its bottom, locked on it | yes |
| S31.2 | on I03.2 | cap on the powder vial | I04 | 0, 0, 51 mm from its bottom, locked on it | yes |
| S31.3 | on I03.3 | cap on the powder vial | I04 | 0, 0, 51 mm from its bottom, locked on it | yes |

A batch is 4 of I01. When it ends: every I01 on S20, every I02 on S30, every I03 on S21, every I04 on S31, every I05 on S10.

## Methods and equipment

| module | role | method | conditions (source / estimate / open) | equipment |
|---|---|---|---|---|
| M02 | process | Each sample vial is clamped, uncapped with the chuck, filled with 10.0 mL ethanol from the nozzle above its mouth, receives the weighed powder poured from a boat tipped above the rim without touching the vial, and is capped again by the same chuck to a controlled torque; the three powder vials are uncapped once at the start and closed again at the end. | closing torque: 1.0 N*m target, accepted range 0.5 to 1.5 N*m [estimate]; unscrewing: up to 3 turns at 60 rpm, lift 0.012 m once the cap turns free [estimate]; vial clamp force: at least 120 N normal force on two pads (0.5 MPa on a bore of 20 mm gives 157 N) [estimate]; ethanol volume: 10.0 mL in one full stroke of a 10 mL syringe, 0.7 mL/s, nozzle tip 0.019 m above the vial mouth, no contact [estimate] [E04]; boat pour: slide 0.10 m, tilt 120 degrees, three taps of 0.3 s, hold 5 s; the whole boat at least 10 mm above the vial rim, no contact with the vial; at most 3 rounds with a residue weighing between [estimate]; ethanol volume: 10.0 mL +/-1 % (9.90 to 10.10 mL) [estimate] [E04]; closing torque: 1.0 N*m +/-10 % at the chuck, logged for each vial [open]; powder left in the boat: at most 1 mg after the pour [estimate] [E03] | custom: custom station on the principle of the PAL DeCapper (screw-cap chuck with a defined torque); Tecan Cavro XLP 6000 for the solvent chuck station and boat tilter built here; syringe pump bought [E04, E05] |
| M03 | process | Tare the empty boat, dose by pulses of vibration with the vial tipped just below the angle at which the powder flows alone, read the balance after each pulse, stop at the target, record the mass; later weigh the emptied boat to show that at most 1 mg is left. | balance reading: 0.1 mg readability, 3 s wait after each pulse (settling time 1.5 s), reading in the closed-top state not needed [source] [E03]; tilt angle of the vial: 110 degrees from upright (mouth 20 degrees below horizontal); to be tuned per powder [open]; pulse: vibration pulses of 0.3 s while the mass is below 85 % of the target, then 0.1 s pulses; at most 80 pulses [estimate] [E01]; stop rule: stop when the mass is within +/-1 % or +/-2 mg of the target (whichever is larger); a mass above the window ends the batch as failed [estimate] [E01]; weighing boat: disposable antistatic boat 50 x 40 x 10 mm with a 10 mm spout, one per vial [open]; dose accuracy: within +/-1 % of the target or +/-2 mg, whichever is larger (0.10 to 1.50 g) [open] [E01, E03]; mass record: the mass of every dose is stored with the vial number [estimate]; residue in the boat: at most 1 mg after the pour (checked by weighing the emptied boat) [estimate] [E03] | custom: METTLER TOLEDO balance with a made draft shield, top panel, pedestal and tilt-and-tap doser XPR204-class balance (candidate) plus built parts [E01, E03, E07] |
| M04 | process | Vortex the capped vial in rounds of 60 s at 1500 rpm; after each round, at rest, read the two beams; stop when the ratio lower/upper is at least 0.97, at most 8 rounds; if it is not reached, the batch stops as failed. | stirring method: vortex orbital motion, orbit 4.5 mm, of the closed vial [estimate]; speed: 1500 rpm [open]; round time and number: 60 s per round, 2 rounds expected, at most 8 [open]; reading: 5 s after the stop, two beams at 6 mm and 30 mm above the vial base, 650 nm; dissolved when lower/upper >= 0.97 [open] [E06]; dissolved: no solid visible; lower/upper beam ratio >= 0.97 on two reads 5 s apart [open] [E06]; leak during stirring: no liquid on the holder after the last round [open] | automated_manual: IKA MS 3 digital / MS 3 control class (candidate) [E06] |

## Ways considered

For each task: the way chosen, the other ways looked at and why they were not taken. A comparison of statements, not a test.

| module | chosen | compared on | why | other way | why not |
|---|---|---|---|---|---|
| M02 | Each sample vial is clamped, uncapped with the chuck, filled with 10.0 mL ethanol from the nozzle above its mouth, receives the weighed powder poured from a boat tipped above the rim without touching the vial, and is capped again by the same chuck to a controlled torque; the three powder vials are uncapped once at the start and closed again at the end. | meets the closing torque and the clamp force (R20, R05), keeps each cap for its own vial, accuracy of the 10.0 mL dose (R02), no electrical part near the open vial (R15) | A torque-controlled chuck on a swing-and-lift head with cap seats is the only way examined that gives a measured torque of 1.0 N*m and parks the caps; a 10 mL syringe pump gives the dose at full stroke; a boat tilter pours without the gripper entering the balance chamber (chart F01, F02, F04). | Arm wrist twist of the cap at a fixed holder | The 30 N gripper holds a cap with at most about 0.35 N*m by friction, below the proposed 1.0 N*m, and the torque is not metered (R20). |
| M02 | Each sample vial is clamped, uncapped with the chuck, filled with 10.0 mL ethanol from the nozzle above its mouth, receives the weighed powder poured from a boat tipped above the rim without touching the vial, and is capped again by the same chuck to a controlled torque; the three powder vials are uncapped once at the start and closed again at the end. | meets the closing torque and the clamp force (R20, R05), keeps each cap for its own vial, accuracy of the 10.0 mL dose (R02), no electrical part near the open vial (R15) | A torque-controlled chuck on a swing-and-lift head with cap seats is the only way examined that gives a measured torque of 1.0 N*m and parks the caps; a 10 mL syringe pump gives the dose at full stroke; a boat tilter pours without the gripper entering the balance chamber (chart F01, F02, F04). | Commercial screw-cap decapper of the PAL DeCapper class | Torque value, size, price and a way to keep the cap for its vial and to load it by the arm are not shown on the page read (E05). [E05] |
| M02 | Each sample vial is clamped, uncapped with the chuck, filled with 10.0 mL ethanol from the nozzle above its mouth, receives the weighed powder poured from a boat tipped above the rim without touching the vial, and is capped again by the same chuck to a controlled torque; the three powder vials are uncapped once at the start and closed again at the end. | meets the closing torque and the clamp force (R20, R05), keeps each cap for its own vial, accuracy of the 10.0 mL dose (R02), no electrical part near the open vial (R15) | A torque-controlled chuck on a swing-and-lift head with cap seats is the only way examined that gives a measured torque of 1.0 N*m and parks the caps; a 10 mL syringe pump gives the dose at full stroke; a boat tilter pours without the gripper entering the balance chamber (chart F01, F02, F04). | Timed peristaltic pump for the ethanol | No feedback; +/-1 % of 10 mL is not shown; the syringe pump has a stated full-stroke accuracy (E04). [E04] |
| M02 | Each sample vial is clamped, uncapped with the chuck, filled with 10.0 mL ethanol from the nozzle above its mouth, receives the weighed powder poured from a boat tipped above the rim without touching the vial, and is capped again by the same chuck to a controlled torque; the three powder vials are uncapped once at the start and closed again at the end. | meets the closing torque and the clamp force (R20, R05), keeps each cap for its own vial, accuracy of the 10.0 mL dose (R02), no electrical part near the open vial (R15) | A torque-controlled chuck on a swing-and-lift head with cap seats is the only way examined that gives a measured torque of 1.0 N*m and parks the caps; a 10 mL syringe pump gives the dose at full stroke; a boat tilter pours without the gripper entering the balance chamber (chart F01, F02, F04). | Arm side-grip pour of the boat over the vial | The gripper body (about 150 mm long) does not fit the 160 x 137 mm chamber of the balance; it needs a regrip seat and more carries (E03). [E03] |
| M03 | Tare the empty boat, dose by pulses of vibration with the vial tipped just below the angle at which the powder flows alone, read the balance after each pulse, stop at the target, record the mass; later weigh the emptied boat to show that at most 1 mg is left. | takes the powder from its own 20 mL vial (R09), dose accuracy and a residue check (R03, R04), no carry-over (R17), no manual work in a batch (R23) | A tilt-and-tap doser over an analytical balance with a disposable boat per vial takes the powder as supplied, closes the loop on the 0.1 mg reading and avoids a vessel that touches two vials (chart F03, F05). | Gravimetric dosing instrument with dosing heads (Quantos class) | The powder has to be poured by hand into a dosing head, which the request does not allow and the powder vial does not fit (E07). [E07] |
| M03 | Tare the empty boat, dose by pulses of vibration with the vial tipped just below the angle at which the powder flows alone, read the balance after each pulse, stop at the target, record the mass; later weigh the emptied boat to show that at most 1 mg is left. | takes the powder from its own 20 mL vial (R09), dose accuracy and a residue check (R03, R04), no carry-over (R17), no manual work in a batch (R23) | A tilt-and-tap doser over an analytical balance with a disposable boat per vial takes the powder as supplied, closes the loop on the 0.1 mg reading and avoids a vessel that touches two vials (chart F03, F05). | Arm-held tilt and shake of the powder vial over the boat | No evidence of the accuracy and the gripper body does not fit the chamber (E03). [E03] |
| M03 | Tare the empty boat, dose by pulses of vibration with the vial tipped just below the angle at which the powder flows alone, read the balance after each pulse, stop at the target, record the mass; later weigh the emptied boat to show that at most 1 mg is left. | takes the powder from its own 20 mL vial (R09), dose accuracy and a residue check (R03, R04), no carry-over (R17), no manual work in a batch (R23) | A tilt-and-tap doser over an analytical balance with a disposable boat per vial takes the powder as supplied, closes the loop on the 0.1 mg reading and avoids a vessel that touches two vials (chart F03, F05). | Spatula scooping by the arm | Up to 30 scoops per 1.5 g by the one arm, three spatulas and a holder; accuracy of 2 mg is reported only for a dual-arm robot (E02). [E02] |
| M03 | Tare the empty boat, dose by pulses of vibration with the vial tipped just below the angle at which the powder flows alone, read the balance after each pulse, stop at the target, record the mass; later weigh the emptied boat to show that at most 1 mg is left. | takes the powder from its own 20 mL vial (R09), dose accuracy and a residue check (R03, R04), no carry-over (R17), no manual work in a batch (R23) | A tilt-and-tap doser over an analytical balance with a disposable boat per vial takes the powder as supplied, closes the loop on the 0.1 mg reading and avoids a vessel that touches two vials (chart F03, F05). | One reusable weighing vessel cleaned between vials | Cleaning between powders cannot be shown without a test and adds a rinse line and liquid waste (R17, R19). |
| M04 | Vortex the capped vial in rounds of 60 s at 1500 rpm; after each round, at rest, read the two beams; stop when the ratio lower/upper is at least 0.97, at most 8 rounds; if it is not reached, the batch stops as failed. | dissolves 0.1 to 1.5 g of soluble powder in 10 mL in a closed vial (R06), a decision from a reading (R21), does not hold the single carrier (R22), no change of the vial's content (R08) | A vortex mixer on its own place with a two-beam ratio reading leaves the arm free, needs nothing inside the vial and gives a reading that stands in for a reference (chart F07, F08). | Arm shaking of the capped vial | Ties the single carrier to each vial for every stirring round and shows no benefit (R22, R24). |
| M04 | Vortex the capped vial in rounds of 60 s at 1500 rpm; after each round, at rest, read the two beams; stop when the ratio lower/upper is at least 0.97, at most 8 rounds; if it is not reached, the batch stops as failed. | dissolves 0.1 to 1.5 g of soluble powder in 10 mL in a closed vial (R06), a decision from a reading (R21), does not hold the single carrier (R22), no change of the vial's content (R08) | A vortex mixer on its own place with a two-beam ratio reading leaves the arm free, needs nothing inside the vial and gives a reading that stands in for a reference (chart F07, F08). | Magnetic stir bar in each vial | Puts an object into the empty vial; the request has the vials arrive empty (changes the request). |
| M04 | Vortex the capped vial in rounds of 60 s at 1500 rpm; after each round, at rest, read the two beams; stop when the ratio lower/upper is at least 0.97, at most 8 rounds; if it is not reached, the batch stops as failed. | dissolves 0.1 to 1.5 g of soluble powder in 10 mL in a closed vial (R06), a decision from a reading (R21), does not hold the single carrier (R22), no change of the vial's content (R08) | A vortex mixer on its own place with a two-beam ratio reading leaves the arm free, needs nothing inside the vial and gives a reading that stands in for a reference (chart F07, F08). | Camera image analysis for the dissolution check | Needs a window, constant lighting and a vision routine; glare and wall deposits disturb it (E06); kept as the alternative K04. [E06] |

## Equipment fit

What the task needs set against what the chosen device gives, row by row, with where the number comes from.

| module | for | needs | gives | basis |
|---|---|---|---|---|
| M02 | closing torque | 1.0 N*m target in 0.5 to 1.5 N*m | servo with 15:1 gearhead about 3 N*m continuous; torque sensor 0 to 5 N*m | estimate |
| M02 | unscrewing | up to 3 turns, 60 rpm | continuous rotation of the chuck | estimate |
| M02 | vial clamp force | >= 120 N normal force | 157 N at 0.5 MPa with a 20 mm bore (pressure x area) | estimate |
| M02 | ethanol volume | 10.0 mL +/-1 % | 10 mL syringe, accuracy <= 0.5 % at full stroke (water, 23 C) | source [E04] |
| M02 | boat pour | spout over the vial mouth (17.5 mm) with the whole boat at least 10 mm above the rim, tilt 120 degrees, three taps | slide 0.10 m, tilt servo 0 to 120 degrees | estimate |
| M02 | R20 | a torque range with a stated basis | 0.5 to 1.5 N*m, target 1.0 N*m; no source found for 22-400 caps | open |
| M03 | balance reading | 0.1 mg readability, settling < 3 s | XPR204: 0.1 mg, settling 1.5 s | source [E03] |
| M03 | R03 | +/-2 mg at 0.10 g with an uncertainty well below it | repeatability 0.05 mg (typ. 0.04 mg), minimum weight (U = 1 %) 8.2 mg | source [E03] |
| M03 | tilt angle of the vial | 110 degrees, mouth over the boat | tilt servo 0 to 110 degrees; slide 0.12 m | estimate |
| M03 | pulse | 0.1 to 0.3 s pulses, at most 80 | eccentric micro vibration motor; controller timing | open [E01] |
| M03 | stop rule | stop within the window; overshoot detected | balance readings after each pulse; no way to take powder back | estimate [E01] |
| M03 | weighing boat | fits the pocket 56 x 46 mm and the gripper; spout 10 mm | disposable boat of 50 x 40 x 10 mm class, not chosen | open |
| M03 | M03-R02 | aperture of at least 115 x 45 mm for the fingers | made top panel opens 125 x 138 mm | estimate [E03] |
| M04 | stirring method | orbital agitation of a closed 20 mL vial with 10 mL liquid | orbital vortex mixer, orbit about 4.5 mm | open |
| M04 | speed | 1500 rpm | 0 to 3000 rpm listed by retailers (not from a data sheet read here) | open |
| M04 | round time and number | 60 s, up to 8 rounds | timer 1 s to 999 min listed by retailers; time is set by the controller | open |
| M04 | reading | two beams 6 and 30 mm above the vial base at rest | LED and photodiode blocks in the collar; the vial is clear glass | estimate [E06] |

## Connections

| id | kind | from | port | to | port | note |
|---|---|---|---|---|---|---|
| W01 | power | M05 | motor driver outputs (swing actuator, chuck servo, lift stepper) | M02 | back connector rail (x 220 to 266 mm, y 124 mm, back edge of the plate) | Motor cables of the swing actuator, the chuck servo and the lift stepper end on the back rail, away from the arm's way (request M02:Q01). The tilter drives are on W14 (front rail). |
| W02 | signal | M05 | PLC I/O and encoder lines | M02 | back connector rail (x 220 to 266 mm, y 124 mm): torque sensor, lift switch | Torque sensor signal in a shielded cable, lift switch with it, on the back rail (request M02:Q01). The tilter switch is on W15 (front rail). |
| W03 | power | M05 | 24 V DC out | M02 | front connector rail (x 298 to 338 mm, y 656 mm): syringe pump 24 V | 24 V, 1 A peak, to the front rail where the pump stands (request M02:Q03). |
| W04 | signal | M05 | RS-485 / RS-232 port | M02 | front connector rail (x 298 to 338 mm, y 656 mm): syringe pump RS-485 | RS-485 of the pump on the front rail (request M02:Q03). |
| W05 | air | M05 | valve manifold outputs 0.5 MPa | M02 | east air rail (x 476 mm, y 288 and 318 mm): clamp cylinder, two 6 mm tubes | Two 6 mm tubes at 0.5 MPa reach the east air rail through the 40 mm gap to M01, not across the arm's way (request M02:Q02). The twin 4 mm hose of the cap jaws is W13. |
| W06 | power | M05 | doser supplies and drivers: 12 V and 5 V rails (or two converters), TTL servo interface, 3.7 V PWM channel, two bipolar chopper drivers | M03 | connectors J1 to J7 on the front edge of the module | For the doser: 12 V and 5 V rails (or two converters) with a TTL servo interface for the Dynamixel XM430 (cradle tilt) and XL330 (tray lid); a 3.7 V PWM channel for the vibrator (pulses of 0.1 to 1 s); two bipolar chopper drivers set to 1.5 A for the two stepper actuators (panel, cradle slide); seven connectors J1 to J7 on the front edge of M03 (request M03:Q01). The balance has its own mains adapter. |
| W07 | signal | M05 | PLC serial / USB | M03 | balance interface | Balance reading and tare; the balance has its own mains adapter via W06. |
| W08 | power | M05 | switched mains outlet | M04 | J1 (C14 inlet) on the +x edge (x 900 mm, y 94 mm, z 29 to 54 mm) | Switched mains line, about 20 W, with a C13 plug for J1, through the 70 mm gap between M04 and M03 and long enough to reach the +x edge (request M04:Q02). |
| W09 | signal | M05 | USB host port (type A), or an RS-232 to USB converter in the cabinet | M04 | J2 USB feed-through on the +x edge (x 900 mm, y 170 mm, z 29 to 54 mm) | USB A-to-B cable of up to 3 m from the host port, ending in a type A plug at the module edge J2; the mixer is started, stopped and set from the cabinet. Laid through the 70 mm gap between M04 and M03 (request M04:Q01). |
| W10 | signal | M04 | J3 (M12 socket) on the +x edge (x 900 mm, y 132 mm, z 29 to 54 mm): photodiode amplifier | M05 | PLC analog inputs, by a cable with an M12 5-pole plug for J3 | Cable with an M12 5-pole plug for J3 (5 V and two analog lines to the PLC), through the 70 mm gap between M04 and M03, long enough to reach the +x edge; flexible loop at the orbiting blocks (request M04:Q02). |
| W11 | power | M05 | xArm control box robot cable | M01 | arm base connector | Standard arm cable, routed on the bench behind the arm, not across its way. |
| W12 | signal | M05 | safety relay contacts | M01 | arm emergency-stop input | Emergency stop of the whole system. |
| W13 | air | M05 | valve manifold outputs 0.5 MPa (cap jaws) | M02 | back connector rail (x 220 to 266 mm, y 124 mm): twin 4 mm hose to the chuck rotary union | Twin 4 mm air hose for the cap jaws, led to the same back rail as the motor and signal cables of W01 and W02 (request M02:Q01, which names the hose of W05). |
| W14 | power | M05 | motor driver outputs and servo supply (tilter) | M02 | front connector rail (x 298 to 338 mm, y 656 mm): tilt servo, tilter stepper | Tilt servo and tilter stepper cables to the front rail where the tilter stands (request M02:Q03). |
| W15 | signal | M05 | PLC I/O | M02 | front connector rail (x 298 to 338 mm, y 656 mm): tilter switch | Tilter end switch on the front rail (request M02:Q03). |
| W17 | power | M05 | glands in the back wall of the cabinet at y 735 mm (all thirteen cables of M05 leave here) | M03 | free strip of 15 mm between M03 (y 30 to 720 mm) and M05 (y 735 mm), kept free of fixed items, with a cable trough of about 15 x 30 mm along it from x 1070 mm toward the arm side | The cables of M05 to M01, M02 and M04 run along the bench through this trough. M03 keeps the strip free of fixed items and its footprint ends at y 720 mm; the trough ends at the arm side of M03 (x about 970 mm) where the lines continue to M01, M02 and M04 (W08 to W15 and W11, W12 at their own ends). |
| W18 | signal | M03 | boat seats S10.1 to S10.4 (tray) and S11 (pedestal): pockets with relief slots 40 mm wide along y at the two short ends | M01 | gripper grasp (wrist turn of the xArm gripper) | Grasp rule at the boat seats of M03: the gripper fingers close along x of the space, with pads 20 mm wide on the two short ends of the boat (the 50 mm edge), because the relief slots are 40 mm wide along y and the pads enter them only closing along x. M02 gives S06 as closing along y, so the arm turns the gripper by 90 degrees between S06 and these seats (request M03:Q02). |

## Workflow

| step | what happens | module | once per | requirement |
|---|---|---|---|---|
| 0 | (Support, before step 1) Open the three capped powder vials so their powder can be dosed; their caps wait on their own seats. | M02 | batch | R09 |
| 1 | Uncapping: remove the screw cap from an empty, capped vial and keep the cap for the same vial. | M02 | sample | R01 |
| 2 | Solvent dispensing: add a target volume of solvent to the open vial. | M02 | sample | R02 |
| 3 | Powder weighing: weigh out a target mass of powder and record the mass. | M03 | sample | R03 |
| 4 | Powder addition: put all of the weighed powder into the vial that holds the solvent. | M02 | sample | R04 |
| 5 | Capping: screw the cap back onto the vial. | M02 | sample | R05 |
| 6 | Stirring: stir the capped vial until the powder is dissolved. | M04 | sample | R06 |
| 7 | Return to storage: when the stirring is finished, put the capped vial back into the storage rack, into the place it was taken from. | M01 | sample | R07 |
| 8 | (Support, after step 7) Close the three powder vials again with their own caps. | M02 | batch | R09 |

## Operations

What happens to the items, in order. A step done once per sample is gone through for the first sample, then the next; one batch is 342 rows.

| id | step | kind | item | from | to | by | motions | held over | wait (s) | takes (s) | repeat | what happens |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| O01 | 0 | transfer | I03 | S21.1 | S07 | M01 |  |  |  |  |  | Arm takes the capped powder vial 1 from the powder rack to the nest of M02. |
| O02 | 0 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp closes on powder vial 1. |
| O03 | 0 | transfer | I04 | S31.1 | S03 | M02 | swing, lift, chuck jaws, chuck spin, lift, swing, lift, chuck jaws, lift |  |  | 50 |  | The chuck takes the cap of powder vial 1, unscrews it, lifts it and sets it on cap seat 1. |
| O04 | 0 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp opens; powder vial 1 is open. |
| O05 | 0 | transfer | I03 | S07 | S21.1 | M01 |  |  |  |  |  | Arm sets the open powder vial 1 back in its pocket of the powder rack. |
| O06 | 0 | transfer | I03 | S21.2 | S07 | M01 |  |  |  |  |  | Arm takes the capped powder vial 2 from the powder rack to the nest of M02. |
| O07 | 0 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp closes on powder vial 2. |
| O08 | 0 | transfer | I04 | S31.2 | S04 | M02 | swing, lift, chuck jaws, chuck spin, lift, swing, lift, chuck jaws, lift |  |  | 50 |  | The chuck takes the cap of powder vial 2, unscrews it, lifts it and sets it on cap seat 2. |
| O09 | 0 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp opens; powder vial 2 is open. |
| O10 | 0 | transfer | I03 | S07 | S21.2 | M01 |  |  |  |  |  | Arm sets the open powder vial 2 back in its pocket of the powder rack. |
| O11 | 0 | transfer | I03 | S21.3 | S07 | M01 |  |  |  |  |  | Arm takes the capped powder vial 3 from the powder rack to the nest of M02. |
| O12 | 0 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp closes on powder vial 3. |
| O13 | 0 | transfer | I04 | S31.3 | S05 | M02 | swing, lift, chuck jaws, chuck spin, lift, swing, lift, chuck jaws, lift |  |  | 50 |  | The chuck takes the cap of powder vial 3, unscrews it, lifts it and sets it on cap seat 3. |
| O14 | 0 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp opens; powder vial 3 is open. |
| O15 | 0 | transfer | I03 | S07 | S21.3 | M01 |  |  |  |  |  | Arm sets the open powder vial 3 back in its pocket of the powder rack. |
| O16 | 1 | transfer | I01 | S20 | S01 | M01 |  |  |  |  |  | Arm takes the capped empty vial from its rack pocket and sets it in the nest of M02. |
| O17 | 1 | act | I01 | S01 |  | M02 | vial clamp |  |  | 2 |  | Clamp closes on the vial. |
| O18 | 1 | transfer | I02 | S30 | S02 | M02 | swing, lift, chuck jaws, chuck spin, lift, swing |  |  | 45 |  | The chuck takes the cap, unscrews it, lifts it and swings to the park position holding it; the vial stays clamped and open. |
| O19 | 2 | act | I01 | S01 |  | M02 | swing, lift, syringe plunger, lift, swing |  |  | 45 |  | The head swings 15 degrees so the nozzle stands over the mouth; the pump delivers 10.0 mL ethanol; the head returns to the park position. |
| O20 | 3 | act |  |  |  | M03 | top panel slide |  |  | 4 |  | The top panel opens. |
| O21 | 3 | act |  |  |  | M03 | tray lid |  |  | 3 |  | The tray lid opens. |
| O22 | 3 | transfer | I05 | S10 | S11 | M01 |  |  |  |  |  | Arm takes the boat of this vial from the tray and sets it on the pedestal in the chamber. |
| O23 | 3 | act |  |  |  | M03 | tray lid |  |  | 3 |  | The tray lid closes. |
| O24 | 3 | act |  |  |  | M03 | top panel slide |  |  | 4 |  | The top panel closes. |
| O25 | 3 | act | I05 | S11 |  | M03 |  |  | 3 | 2 |  | The balance is tared with the empty boat. |
| O26 | 3 | transfer | I03 | ['S21.1', 'S21.2', 'S21.3', 'S21.1'] | S12 | M01 |  |  |  |  |  | Arm takes the open powder vial of this sample's powder from its rack pocket and sets it in the cradle. |
| O27 | 3 | act |  |  |  | M03 | top panel slide |  |  | 4 |  | The top panel opens. |
| O28 | 3 | act | I03 | S12 |  | M03 | cradle slide, cradle tilt |  |  | 15 |  | The cradle slides over the rim and tips the powder vial 110 degrees over the boat. |
| O29 | 3 | act | I03 | S12 |  | M03 | vibrator |  |  | 1 | X01 | One vibration pulse; powder falls into the boat. |
| O30 | 3 | act | I05 | S11 |  | M03 |  |  | 3 | 1 | X01 | After the settling wait the balance is read and compared with the target window. |
| O31 | 3 | act | I03 | S12 |  | M03 | cradle tilt, cradle slide |  |  | 15 |  | The cradle tips the vial upright and slides out. |
| O32 | 3 | act |  |  |  | M03 | top panel slide |  |  | 4 |  | The top panel closes. |
| O33 | 3 | act | I05 | S11 |  | M03 |  |  | 3 | 2 |  | The final mass is read and recorded for this vial. |
| O34 | 3 | transfer | I03 | S12 | ['S21.1', 'S21.2', 'S21.3', 'S21.1'] | M01 |  |  |  |  |  | Arm takes the powder vial from the cradle back to its rack pocket. |
| O35 | 4 | act |  |  |  | M03 | top panel slide |  |  | 4 | X02 | The top panel opens. |
| O36 | 4 | transfer | I05 | S11 | S06 | M01 |  |  |  |  | X02 | Arm takes the boat (with the weighed powder, or still holding powder) from the pedestal to the cradle of the tilter of M02. |
| O37 | 4 | act |  |  |  | M03 | top panel slide |  |  | 4 | X02 | The top panel closes. |
| O38 | 4 | act | I05 | S06 |  | M02 | tilter slide, tilter tilt, tilter tilt, tilter slide |  |  | 30 | X02 | The carriage slides the boat over the vial mouth, the whole boat staying at least 10 mm above the vial rim; the cradle tips 120 degrees with three taps without the boat touching the vial, tips back, and the carriage slides out. |
| O39 | 4 | act |  |  |  | M03 | top panel slide |  |  | 4 | X02 | The top panel opens. |
| O40 | 4 | transfer | I05 | S06 | S11 | M01 |  |  |  |  | X02 | Arm takes the emptied boat back to the pedestal. |
| O41 | 4 | act |  |  |  | M03 | top panel slide |  |  | 4 | X02 | The top panel closes. |
| O42 | 4 | act | I05 | S11 |  | M03 |  |  | 3 | 2 | X02 | The balance weighs the emptied boat; a residue of at most 1 mg ends the repeat. |
| O43 | 4 | act |  |  |  | M03 | top panel slide |  |  | 4 |  | The top panel opens. |
| O44 | 4 | act |  |  |  | M03 | tray lid |  |  | 3 |  | The tray lid opens. |
| O45 | 4 | transfer | I05 | S11 | S10 | M01 |  |  |  |  |  | Arm takes the used boat from the pedestal to its own pocket of the closed tray (a short way inside M03). |
| O46 | 4 | act |  |  |  | M03 | tray lid |  |  | 3 |  | The tray lid closes: the used boat and its residue stay in the closed tray. |
| O47 | 4 | act |  |  |  | M03 | top panel slide |  |  | 4 |  | The top panel closes. |
| O48 | 5 | transfer | I02 | S02 | S30 | M02 | swing, lift, chuck spin, chuck jaws, lift, swing |  |  | 50 |  | The chuck takes its cap from the park position, swings to the nest, screws it on to 1.0 N*m, opens, lifts and swings back. |
| O49 | 5 | act | I01 | S01 |  | M02 | vial clamp |  |  | 2 |  | Clamp opens. |
| O50 | 5 | transfer | I01 | S01 | S22 | M01 |  |  |  |  |  | Arm takes the capped vial from the nest and presses it into the holder of the mixer. |
| O51 | 6 | act | I01 | S22 |  | M04 | vortex orbit |  |  | 60 | X03 | The mixer runs 60 s at 1500 rpm. |
| O52 | 6 | act | I01 | S22 |  | M04 |  |  | 5 | 3 | X03 | After 5 s at rest the two beams are read; dissolved when lower/upper >= 0.97. |
| O53 | 7 | transfer | I01 | S22 | S20 | M01 |  |  | 1 |  |  | About 1 s after O52, when the mixer has stopped and the collar pads have opened, the arm takes the vial from the mixer holder by its cap only (pad faces on the cap's 29 mm diameter, 7 mm below the cap top), carries it upright with slow, smooth motions to its own rack pocket, sets it straight down into the centre of the pocket and opens the gripper only when the vial base rests on the pocket floor. |
| O54 | 8 | transfer | I03 | S21.1 | S07 | M01 |  |  |  |  |  | Arm takes the open powder vial 1 to the nest of M02. |
| O55 | 8 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp closes on powder vial 1. |
| O56 | 8 | transfer | I04 | S03 | S31.1 | M02 | swing, lift, chuck jaws, swing, lift, chuck spin, chuck jaws, lift, swing |  |  | 50 |  | The chuck takes the cap from cap seat 1, screws it back on powder vial 1. |
| O57 | 8 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp opens; powder vial 1 is closed. |
| O58 | 8 | transfer | I03 | S07 | S21.1 | M01 |  |  |  |  |  | Arm sets the closed powder vial 1 back in the powder rack. |
| O59 | 8 | transfer | I03 | S21.2 | S07 | M01 |  |  |  |  |  | Arm takes the open powder vial 2 to the nest of M02. |
| O60 | 8 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp closes on powder vial 2. |
| O61 | 8 | transfer | I04 | S04 | S31.2 | M02 | swing, lift, chuck jaws, swing, lift, chuck spin, chuck jaws, lift, swing |  |  | 50 |  | The chuck takes the cap from cap seat 2, screws it back on powder vial 2. |
| O62 | 8 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp opens; powder vial 2 is closed. |
| O63 | 8 | transfer | I03 | S07 | S21.2 | M01 |  |  |  |  |  | Arm sets the closed powder vial 2 back in the powder rack. |
| O64 | 8 | transfer | I03 | S21.3 | S07 | M01 |  |  |  |  |  | Arm takes the open powder vial 3 to the nest of M02. |
| O65 | 8 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp closes on powder vial 3. |
| O66 | 8 | transfer | I04 | S05 | S31.3 | M02 | swing, lift, chuck jaws, swing, lift, chuck spin, chuck jaws, lift, swing |  |  | 50 |  | The chuck takes the cap from cap seat 3, screws it back on powder vial 3. |
| O67 | 8 | act | I03 | S07 |  | M02 | vial clamp |  |  | 2 |  | Clamp opens; powder vial 3 is closed. |
| O68 | 8 | transfer | I03 | S07 | S21.3 | M01 |  |  |  |  |  | Arm sets the closed powder vial 3 back in the powder rack. |

- repeat X01: O29, O30 again until "the balance reading is within +/-1 % or +/-2 mg (whichever is larger) of the target mass" (O30 decides), at most 80 rounds, 20 expected; if it is still not met the batch stops as failed
- repeat X02: O35, O36, O37, O38, O39, O40, O41, O42 again until "the emptied boat weighs at most 1 mg more than empty" (O42 decides), at most 3 rounds, 1 expected; if it is still not met the batch stops as failed
- repeat X03: O51, O52 again until "the two-beam ratio lower/upper is at least 0.97 (powder dissolved)" (O52 decides), at most 8 rounds, 2 expected; if it is still not met the batch stops as failed

Stated times of one normal batch: 2356 s of fixed durations and waits, 5596 s with every repeat at its limit. Moves are not timed here.

## Hand-overs

| id | item | from | to | carried by | note |
|---|---|---|---|---|---|
| L01 | I01 sample vial, empty and capped, upright | M01 | M02 | M01 | From its pocket in the storage rack into the nest; the arm grips the body 10 mm below the cap's top. |
| L02 | I03 powder vial, capped, upright | M01 | M02 | M01 | At the start and end of the batch for opening and closing the three powder vials. |
| L03 | I03 powder vial, open, upright (cap parked in M02) | M02 | M01 | M01 | Back to its rack pocket, open, until the next dose or the end of the batch. |
| L04 | I03 powder vial, open, upright | M01 | M03 | M01 | Into the doser cradle; the spring clamp holds it. |
| L05 | I03 powder vial, open, upright, powder partly used | M03 | M01 | M01 | Back to the powder rack. |
| L06 | I05 boat with the weighed powder | M03 | M02 | M01 | From the pedestal to the tilter cradle; carried level. |
| L07 | I05 emptied boat (residue under 1 mg) | M02 | M03 | M01 | Back to the pedestal for the residue weighing; at most 3 rounds. |
| L08 | I01 sample vial, filled and capped, closed, upright | M02 | M04 | M01 | From the nest to the mixer holder; the vial is closed and has its own cap. |
| L09 | I01 sample vial, capped, solution clear | M04 | M01 | M01 | From the mixer holder to its own pocket of the storage rack. |

## Layout

Space outline (m): [[0, 0], [1.5, 0], [1.5, 0.9], [0, 0.9]], height limit 0.9 m, surface: Flat level bench top; the back edge at y = 0 is against a wall; the operator works from the front edge y = 0.9 m.. A moving part stays 5 mm from an item it passes and does not hold (estimate: The arm carries an item at least 5 mm clear of what it passes (rim of the chamber 0.295 m, pedestal 0.28 m, nest 0.025 m); an item may be off by 2 mm (grip offset of the gripper, 1 mm of mounting of a made pocket, 0.1 mm of arm repeatability), so every pocket has a lead-in and is 6 mm wider than the item.).

| module | size w x d x h (m) | centre x, y (m) | turned (deg) | power (W) | cost low..high |
|---|---|---|---|---|---|
| M01 | 0.44 x 0.64 x 0.6 | 0.74, 0.56 | 0 | 400 | 400..1,200 |
| M02 | 0.44 x 0.54 x 0.45 | 0.26, 0.39 | 0 | 250 | 9,000..14,000 |
| M03 | 0.52 x 0.69 x 0.6 | 1.23, 0.375 | 0 | 120 | 15,000..24,000 |
| M04 | 0.3 x 0.22 x 0.25 | 0.75, 0.125 | 0 | 30 | 2,000..3,800 |
| M05 | 0.4 x 0.15 x 0.4 | 1.27, 0.81 | 0 | 80 | 3,000..6,000 |

Totals: cost 29,400..49,000 USD; power 880 W with everything on, peak 880 W.

## Checks

Kinds: record = the statements are there and agree; sum = numbers added up; geometry = worked out from sizes and places; process = the items followed through one batch; motion = the way of the arm planned through the placed components as boxes; selection = the candidates, their combinations and the recommendation set against each other.

| id | kind | requirement | module | status | reason |
|---|---|---|---|---|---|
| C01 | record |  |  | pass | the file has the fields and ids it needs |
| C02 | record | R01 |  | pass | carried by M02 |
| C03 | record | R02 |  | pass | carried by M02 |
| C04 | record | R03 |  | pass | carried by M03 |
| C05 | record | R04 |  | pass | carried by M02, M03 |
| C06 | record | R05 |  | pass | carried by M02 |
| C07 | record | R06 |  | pass | carried by M04 |
| C08 | record | R07 |  | pass | carried by M01 |
| C09 | record | R08 |  | pass | carried by M01; no workflow step names it |
| C10 | record | R09 |  | pass | carried by M01, M02, M03 |
| C11 | record | R20 |  | pass | carried by M02; no workflow step names it |
| C12 | record | R21 |  | pass | carried by M04; no workflow step names it |
| C13 | record |  |  | pass | every must requirement (24) says where it comes from, why it stands, what counts as met and how and where that is shown |
| C14 | record | R03 |  | unknown | rests on the open value U01 (The batch list: which powder and which target mass (0.10 to 1.50 g) each of the 4 vials gets.), needed for dose range of the doser, number of stock-vial changes, run time: taken as vial 1 citric acid 0.50 g, vial 2 benzoic acid 1.00 g, vial 3 methylparaben 0.10 g, vial 4 citric acid 1.50 g (all three powders and both ends of the range appear) for now; person decides |
| C15 | record | R24 |  | unknown | rests on the open value U01 (The batch list: which powder and which target mass (0.10 to 1.50 g) each of the 4 vials gets.), needed for dose range of the doser, number of stock-vial changes, run time: taken as vial 1 citric acid 0.50 g, vial 2 benzoic acid 1.00 g, vial 3 methylparaben 0.10 g, vial 4 citric acid 1.50 g (all three powders and both ends of the range appear) for now; person decides |
| C16 | record | R03 |  | unknown | rests on the open value U02 (Pouring and flow behaviour of the three powders from a 20 mL vial (angle of repose, bridging, static) and whether a tilt-and-tap doser reaches +/-2 mg at 0.10 g.), needed for choice of the powder doser and its final tap step: taken as tilt-and-tap with balance feedback reaches the tolerance for crystalline powders; to be tested for now; test decides |
| C17 | record | R04 |  | unknown | rests on the open value U02 (Pouring and flow behaviour of the three powders from a 20 mL vial (angle of repose, bridging, static) and whether a tilt-and-tap doser reaches +/-2 mg at 0.10 g.), needed for choice of the powder doser and its final tap step: taken as tilt-and-tap with balance feedback reaches the tolerance for crystalline powders; to be tested for now; test decides |
| C18 | record | R01 |  | unknown | rests on the open value U03 (Neck finish and size of the vial caps (22-400 assumed), cap diameter and height, and whether the cap has a liner.), needed for chuck jaws, vial clamp, cap seats, capping torque: taken as 22-400 phenolic cap, 29 mm outer diameter, 14 mm high, sitting 10 mm over the neck (capped height 65 mm) for now; person decides |
| C19 | record | R05 |  | unknown | rests on the open value U03 (Neck finish and size of the vial caps (22-400 assumed), cap diameter and height, and whether the cap has a liner.), needed for chuck jaws, vial clamp, cap seats, capping torque: taken as 22-400 phenolic cap, 29 mm outer diameter, 14 mm high, sitting 10 mm over the neck (capped height 65 mm) for now; person decides |
| C20 | record | R20 |  | unknown | rests on the open value U03 (Neck finish and size of the vial caps (22-400 assumed), cap diameter and height, and whether the cap has a liner.), needed for chuck jaws, vial clamp, cap seats, capping torque: taken as 22-400 phenolic cap, 29 mm outer diameter, 14 mm high, sitting 10 mm over the neck (capped height 65 mm) for now; person decides |
| C21 | record | R05 |  | unknown | rests on the open value U04 (Closing torque that makes the capped vial leak-tight against ethanol while stirring and that the cap and liner stand.), needed for torque range of the chuck motor and force of the vial clamp: taken as 1.0 N*m (about 9 in-lb) target, range 0.5 to 1.5 N*m; no source found for now; test decides |
| C22 | record | R20 |  | unknown | rests on the open value U04 (Closing torque that makes the capped vial leak-tight against ethanol while stirring and that the cap and liner stand.), needed for torque range of the chuck motor and force of the vial clamp: taken as 1.0 N*m (about 9 in-lb) target, range 0.5 to 1.5 N*m; no source found for now; test decides |
| C23 | record | R17 |  | unknown | rests on the open value U05 (Whether the operator may load disposable weighing boats (a consumable) and the closed boat tray before a batch like the powder; the request lists vials, powder and solvent only.), needed for the way a clean weighing vessel is provided for each vial: taken as yes, boats are consumables loaded before a batch for now; person decides |
| C24 | record | R23 |  | unknown | rests on the open value U05 (Whether the operator may load disposable weighing boats (a consumable) and the closed boat tray before a batch like the powder; the request lists vials, powder and solvent only.), needed for the way a clean weighing vessel is provided for each vial: taken as yes, boats are consumables loaded before a batch for now; person decides |
| C25 | record | R03 |  | unknown | rests on the open value U06 (Whether the draft shield of the chosen analytical balance can have a top aperture of at least 115 x 45 mm (for the gripper fingers) and a side opening for the doser, and whether an automatic-door version with an open interface exists for the model.), needed for balance model and the made draft-shield parts: taken as the balance is fitted with a motorised sliding top panel and a side door made for this cell (custom parts on a bare weighing cell or an automatic-door model) for now; supplier decides |
| C26 | record | R22 |  | unknown | rests on the open value U06 (Whether the draft shield of the chosen analytical balance can have a top aperture of at least 115 x 45 mm (for the gripper fingers) and a side opening for the doser, and whether an automatic-door version with an open interface exists for the model.), needed for balance model and the made draft-shield parts: taken as the balance is fitted with a motorised sliding top panel and a side door made for this cell (custom parts on a bare weighing cell or an automatic-door model) for now; supplier decides |
| C27 | record | R04 |  | unknown | rests on the open value U07 (Size and mass of the weighing boat (disposable, with a pouring spout) and the inner diameter of the vial mouth the spout is held over.), needed for boat seats, finger relief, tilter geometry: taken as boat 50 x 40 x 10 mm with a 10 mm wide spout, 1.2 g; mouth of the vial 17.5 mm inside for now; supplier decides |
| C28 | record | R13 |  | unknown | rests on the open value U08 (Flow and quality of the bench air line (0.6 MPa dry air).), needed for size of the pneumatic clamp, jaws and lid cylinders: taken as at least 30 L/min free air; all pneumatic users run at 0.5 MPa after a regulator for now; person decides |
| C29 | record | R07 |  | unknown | rests on the open value U09 (Geometry of the storage rack (one place per vial): pitch and place of its 4 places.), needed for rack seats and the room for the gripper fingers: taken as a row of 4 places along x with a pitch of 75 mm, each place a round pocket 30 mm wide and 10 mm deep for now; person decides |
| C30 | record | R08 |  | unknown | rests on the open value U09 (Geometry of the storage rack (one place per vial): pitch and place of its 4 places.), needed for rack seats and the room for the gripper fingers: taken as a row of 4 places along x with a pitch of 75 mm, each place a round pocket 30 mm wide and 10 mm deep for now; person decides |
| C31 | record | R06 |  | unknown | rests on the open value U10 (The time the powders need to dissolve by vortexing and the reading that separates dissolved from undissolved (two-beam transmission ratio).), needed for rounds and time of the stirring, threshold of the optical check: taken as rounds of 60 s at 1500 rpm, at most 8 rounds, 2 expected; reading ratio >= 0.97 of the clear solvent for now; test decides |
| C32 | record | R21 |  | unknown | rests on the open value U10 (The time the powders need to dissolve by vortexing and the reading that separates dissolved from undissolved (two-beam transmission ratio).), needed for rounds and time of the stirring, threshold of the optical check: taken as rounds of 60 s at 1500 rpm, at most 8 rounds, 2 expected; reading ratio >= 0.97 of the clear solvent for now; test decides |
| C33 | record | R24 |  | unknown | rests on the open value U10 (The time the powders need to dissolve by vortexing and the reading that separates dissolved from undissolved (two-beam transmission ratio).), needed for rounds and time of the stirring, threshold of the optical check: taken as rounds of 60 s at 1500 rpm, at most 8 rounds, 2 expected; reading ratio >= 0.97 of the clear solvent for now; test decides |
| C34 | selection |  |  | unknown | the recommended combination K01 (F01: F01-B, F02: F02-A, F03: F03-A, F04: F04-A, F05: F05-A, F06: F06-A, F07: F07-A, F08: F08-A, F09: F09-A, F10: F10-A) is not shown to be feasible: F03-A is not decided: not decided for R03: Closed-loop gravimetric dosing reaches +/-2 mg in 80 % of trials for other powders and a valve hand (E01); the tilt-and-tap doser with these three powders at 0.10 g is untested (U02).; F05-A is not decided: not decided for R23: The operator loads boats before a batch like powder and solvent; the request lists vials, powder and solvent (U05).; interface: Needs the draft shield of the balance to take the gripper fingers (>= 115 x 45 mm aperture) and a side opening for the doser (U06), and the arm to reach every seat from the base (checked in the layout step); the boat spout must fit the vial mouth (U07). |
| C35 | selection |  |  | pass | 2 combinations are compared on 6 criteria (Accuracy of volume, mass and transfer, Number of new modules and mechanisms, Cost against the budget limit, Time of one batch against 2 h, Open values the choice rests on, Ethanol and spill safety), in words and numbers with units, without a sum |
| C36 | selection |  |  | pass | every candidate of the recommended combination is carried out by a module: F01-B by M02; F02-A by M02; F03-A by M03; F04-A by M02; F05-A by M03; F06-A by M01; F07-A by M04; F08-A by M04; F09-A by M05; F10-A by M01 |
| C37 | selection |  |  | pass | the candidates were recorded (2026-11-26T21:16:50+09:00) and their combinations examined (2026-11-26T21:17:30+09:00) before any module was designed, and both are recorded as they stand now |
| C38 | record |  |  | pass | link L01: I01 sample vial, empty and capped, upright goes M01 -> M02 by M01; leaves as "Idle at its rest pose, gripper open.", arrives as "Capped sample vial or capped powder vial set upright by the arm; a boat with the weighed powder set on the cradle; an ethanol reservoir loaded; the head parked."; carried out by O01, O06, O11, O16, O54, O59, O64 |
| C39 | record |  |  | pass | link L02: I03 powder vial, capped, upright goes M01 -> M02 by M01; leaves as "Idle at its rest pose, gripper open.", arrives as "Capped sample vial or capped powder vial set upright by the arm; a boat with the weighed powder set on the cradle; an ethanol reservoir loaded; the head parked."; carried out by O01, O06, O11, O16, O54, O59, O64 |
| C40 | record |  |  | pass | link L03: I03 powder vial, open, upright (cap parked in M02) goes M02 -> M01 by M01; leaves as "Sample vial: filled, capped, standing in the nest, clamp open; boat empty on the cradle; caps of powder vials on their seats until the end of the batch, then back on their vials.", arrives as "Idle at its rest pose, gripper open."; carried out by O05, O10, O15, O58, O63, O68 |
| C41 | record |  |  | pass | link L04: I03 powder vial, open, upright goes M01 -> M03 by M01; leaves as "Idle at its rest pose, gripper open.", arrives as "Fresh boats in a closed tray; opened powder vial set upright in the cradle by the arm; top panel closed, cradle retracted."; carried out by O26 |
| C42 | record |  |  | pass | link L05: I03 powder vial, open, upright, powder partly used goes M03 -> M01 by M01; leaves as "Boat with the weighed powder on the pedestal, mass recorded; powder vial back in its rack; used boat in its pocket of the closed tray.", arrives as "Idle at its rest pose, gripper open."; carried out by O34 |
| C43 | record |  |  | pass | link L06: I05 boat with the weighed powder goes M03 -> M02 by M01; leaves as "Boat with the weighed powder on the pedestal, mass recorded; powder vial back in its rack; used boat in its pocket of the closed tray.", arrives as "Capped sample vial or capped powder vial set upright by the arm; a boat with the weighed powder set on the cradle; an ethanol reservoir loaded; the head parked."; carried out by O36 |
| C44 | record |  |  | pass | link L07: I05 emptied boat (residue under 1 mg) goes M02 -> M03 by M01; leaves as "Sample vial: filled, capped, standing in the nest, clamp open; boat empty on the cradle; caps of powder vials on their seats until the end of the batch, then back on their vials.", arrives as "Fresh boats in a closed tray; opened powder vial set upright in the cradle by the arm; top panel closed, cradle retracted."; carried out by O40 |
| C45 | record |  |  | pass | link L08: I01 sample vial, filled and capped, closed, upright goes M02 -> M04 by M01; leaves as "Sample vial: filled, capped, standing in the nest, clamp open; boat empty on the cradle; caps of powder vials on their seats until the end of the batch, then back on their vials.", arrives as "Closed, filled vial with powder (possibly undissolved), set upright by the arm."; carried out by O50 |
| C46 | record |  |  | pass | link L09: I01 sample vial, capped, solution clear goes M04 -> M01 by M01; leaves as "Closed vial with the powder dissolved (ratio >= 0.97), standing in the holder.", arrives as "Idle at its rest pose, gripper open."; carried out by O53 |
| C47 | geometry | R10 |  | pass | 5 footprints lie inside the outline, do not overlap and stay under the height limit |
| C48 | geometry |  |  | pass | 21 seats in the modules and 7 on items, for 5 kinds of item; every seat of a module lies inside its envelope with the whole item |
| C49 | process |  |  | pass | a batch is 4 of I01; 18 items stand on seats when it starts; every step of a module has its operations (68) |
| C50 | process |  |  | pass | 342 rows for 4 samples: every item stands on the seat its operation takes it from, and every seat it goes to is free and made for it |
| C51 | process |  |  | pass | when the batch ends, 18 items stand where it says: I01 on S20, I02 on S30, I03 on S21, I04 on S31, I05 on S10 |
| C52 | sum | R11 |  | pass | the estimates add up to 29,400..49,000, limit 75,000 |
| C53 | sum | R12 |  | pass | the peak is 880 W of 3000 W |
| C54 | geometry |  | M01 | pass | UFACTORY xArm 6 (reach 0.7 m) from its base to the top of the item on each seat it serves: S01 0.39, S06 0.43, S07 0.39, S10.1 0.29, S10.2 0.33, S10.3 0.38, S10.4 0.43, S11 0.58, S12 0.55, S20.1 0.40, S20.2 0.39, S20.3 0.39, S20.4 0.40, S21.1 0.30, S21.2 0.29, S21.3 0.30, S22 0.25 (m, straight line) |
| C55 | geometry |  | M01 | pass | xArm Gripper opens 0 to 84 mm; it grips I01 at 28 mm, I03 at 28 mm, I05 at 40 mm |
| C56 | geometry |  | M01 | pass | xArm Gripper around the item on each seat UFACTORY xArm 6 takes from above, clear of the items on the other seats: closing along x or y at S01; x or y at S06; x or y at S07; x or y at S10.1; x or y at S10.2; x or y at S10.3; x or y at S10.4; x or y at S11; x or y at S12; x or y at S20.1; x or y at S20.2; x or y at S20.3; x or y at S20.4; x or y at S21.1; x or y at S21.2; x or y at S21.3; x or y at S22 |
| C57 | motion |  | M01 | pass | 48 ways of UFACTORY xArm 6 with its gripper and the item, planned from seat to seat through the placed components taken as boxes and past the items on their seats, meet nothing; taken to have moved out of the way: M02 C05 Clamp jaw pad, M02 C22 Boat cradle with tilt servo, M02 C23 Syringe pump, M03 C07 Top panel (made, motorised), M03 C11 Cradle carriage, M03 C12 Cradle tilt servo, M03 C13 Vibrator, M03 C17 Tray lid, M04 C03 Vial holder collar, M04 C04 LED block, M04 C05 Photodiode block; the arm against itself is not checked |
| C58 | process |  | M01 | pass | every part taken to have moved out of the way of UFACTORY xArm 6 is moved by an operation of its own module, or carries the seat |
| C59 | record | R14 |  | pass | taken up by M02, M03, M04, M05 (stated, not verified) |
| C60 | record | R15 |  | pass | taken up by M02, M04 (stated, not verified) |
| C61 | record | R16 |  | pass | taken up by M02, M03, M05 (stated, not verified) |
| C62 | record | R17 |  | pass | taken up by M02, M03 (stated, not verified) |
| C63 | record | R18 |  | pass | taken up by M01, M05 (stated, not verified) |
| C64 | record | R19 |  | pass | taken up by M02, M03 (stated, not verified) |
| C65 | record |  | M01 | pass | the description has what the CAD stage reads |
| C66 | record |  | M02 | pass | the description has what the CAD stage reads |
| C67 | record |  | M03 | pass | the description has what the CAD stage reads |
| C68 | record |  | M04 | pass | the description has what the CAD stage reads |
| C69 | record |  | M05 | pass | the description has what the CAD stage reads |
| C70 | record |  | M02 | pass | method: 5 conditions and 3 quality targets; 0 from a source, 7 estimated, 1 to be confirmed |
| C71 | record |  | M02 | pass | equipment (custom): built here on a known principle; added to run it without a person: torque-controlled chuck with a torque sensor, pneumatic vial clamp, swing-and-lift head with three parked cap seats, boat tilter with a slide and a tilt servo |
| C72 | record |  | M02 | pass | chosen over 4 other ways (Arm wrist twist of the cap at a fixed holder; Commercial screw-cap decapper of the PAL DeCapper class; Timed peristaltic pump for the ethanol; Arm side-grip pour of the boat over the vial) on meets the closing torque and the clamp force (R20, R05), keeps each cap for its own vial, accuracy of the 10.0 mL dose (R02), no electrical part near the open vial (R15): A torque-controlled chuck on a swing-and-lift head with cap seats is the only way examined that gives a measured torque of 1.0 N*m and parks the caps; a 10 mL syringe pump gives the dose at full stroke; a boat tilter pours without the gripper entering the balance chamber (chart F01, F02, F04). |
| C73 | record |  | M02 | unknown | 6 rows set what the task needs against what the device gives; not shown (open, no value, or called a source without evidence): R20 |
| C74 | record | R20 | M02 | unknown | the device of M02 is not shown to meet it: needs a torque range with a stated basis, gives 0.5 to 1.5 N*m, target 1.0 N*m; no source found for 22-400 caps [open] |
| C75 | record |  | M03 | pass | method: 5 conditions and 3 quality targets; 1 from a source, 4 estimated, 3 to be confirmed |
| C76 | record |  | M03 | pass | equipment (custom): built here on a known principle; added to run it without a person: motorised top panel in place of the balance's top door, boat pedestal on the pan, tilting cradle on a rail with a vibrator, hinged tray lid |
| C77 | record |  | M03 | pass | chosen over 4 other ways (Gravimetric dosing instrument with dosing heads (Quantos class); Arm-held tilt and shake of the powder vial over the boat; Spatula scooping by the arm; One reusable weighing vessel cleaned between vials) on takes the powder from its own 20 mL vial (R09), dose accuracy and a residue check (R03, R04), no carry-over (R17), no manual work in a batch (R23): A tilt-and-tap doser over an analytical balance with a disposable boat per vial takes the powder as supplied, closes the loop on the 0.1 mg reading and avoids a vessel that touches two vials (chart F03, F05). |
| C78 | record |  | M03 | unknown | 7 rows set what the task needs against what the device gives; not shown (open, no value, or called a source without evidence): pulse, weighing boat |
| C79 | record |  | M04 | pass | method: 4 conditions and 2 quality targets; 0 from a source, 1 estimated, 5 to be confirmed |
| C80 | record |  | M04 | pass | equipment (automated_manual): IKA MS 3 digital / MS 3 control class (candidate); added to run it without a person: vial holder collar with spring pads on the platform, two-beam LED and photodiode blocks and amplifier, remote start, stop and speed from the cabinet |
| C81 | record |  | M04 | pass | chosen over 3 other ways (Arm shaking of the capped vial; Magnetic stir bar in each vial; Camera image analysis for the dissolution check) on dissolves 0.1 to 1.5 g of soluble powder in 10 mL in a closed vial (R06), a decision from a reading (R21), does not hold the single carrier (R22), no change of the vial's content (R08): A vortex mixer on its own place with a two-beam ratio reading leaves the arm free, needs nothing inside the vial and gives a reading that stands in for a reference (chart F07, F08). |
| C82 | record |  | M04 | unknown | 4 rows set what the task needs against what the device gives; not shown (open, no value, or called a source without evidence): stirring method, speed, round time and number |
| C83 | geometry |  | M02 | pass | 26 placed components stay inside the envelope, also at the end of 7 motions |
| C84 | geometry |  | M03 | pass | 18 placed components stay inside the envelope, also at the end of 4 motions |
| C85 | geometry |  | M04 | pass | 6 placed components stay inside the envelope |
| C86 | geometry |  | M05 | pass | 9 placed components stay inside the envelope |
| C87 | record |  |  | pass | power and control parts stand in M05; 17 connections reach every powered new module |
| C88 | record |  | M01 | pass | C01 xArm 6 robot arm: the arm is part of ufactory_xarm6: 7 joints and 7 link meshes in its kinematics, the mesh files are there, USD Ufactory/xarm6/xarm6.usd is there; C02 xArm gripper: the tool xArm Gripper is part of ufactory_xarm6: 6 joints and 7 link meshes in its kinematics, mounted on link_eef, the mesh files are there, the arm's USD names 7 of its 7 links, USD Ufactory/xarm_gripper/xarm_gripper.usd is there |
| C89 | process |  |  | pass | repeat X01: O29, O30 are done again until "the balance reading is within +/-1 % or +/-2 mg (whichever is larger) of the target mass" (O30 decides), at most 80 rounds, 20 expected in a normal batch; every round up to the last starts from where the round before ended |
| C90 | process |  |  | pass | repeat X02: O35, O36, O37, O38, O39, O40, O41, O42 are done again until "the emptied boat weighs at most 1 mg more than empty" (O42 decides), at most 3 rounds, 1 expected in a normal batch; every round up to the last starts from where the round before ended |
| C91 | process |  |  | pass | repeat X03: O51, O52 are done again until "the two-beam ratio lower/upper is at least 0.97 (powder dissolved)" (O52 decides), at most 8 rounds, 2 expected in a normal batch; every round up to the last starts from where the round before ended |
| C92 | process | R01 |  | pass | 12 rows of one batch carry out its steps, every repeat played to its limit: every item stands on the seat its operation takes it from, and every seat it goes to is free and made for it |
| C93 | process | R02 |  | pass | 4 rows of one batch carry out its steps, every repeat played to its limit: every item stands on the seat its operation takes it from, and every seat it goes to is free and made for it |
| C94 | process | R03 |  | pass | 692 rows of one batch carry out its steps, every repeat played to its limit: every item stands on the seat its operation takes it from, and every seat it goes to is free and made for it |
| C95 | process | R04 |  | pass | 116 rows of one batch carry out its steps, every repeat played to its limit: every item stands on the seat its operation takes it from, and every seat it goes to is free and made for it |
| C96 | process | R05 |  | pass | 12 rows of one batch carry out its steps, every repeat played to its limit: every item stands on the seat its operation takes it from, and every seat it goes to is free and made for it |
| C97 | process | R06 |  | pass | 64 rows of one batch carry out its steps, every repeat played to its limit: every item stands on the seat its operation takes it from, and every seat it goes to is free and made for it |
| C98 | process | R07 |  | pass | 4 rows of one batch carry out its steps, every repeat played to its limit: every item stands on the seat its operation takes it from, and every seat it goes to is free and made for it |
| C99 | process | R09 |  | pass | 30 rows of one batch carry out its steps, every repeat played to its limit: every item stands on the seat its operation takes it from, and every seat it goes to is free and made for it |
| C100 | sum |  |  | pass | 48 of 68 operations state a time (O02, O03, O04, O07, O08, O09, O12, O13, ...): one normal batch states 2356 s of fixed durations and waits, 5596 s with every repeat at its limit; the moves themselves are not timed here |

## Assumptions and open points

- M01: Peak power of the arm about 400 W (estimate).
- M01: Geometry of the storage rack as in U09.
- M02: Cap 29 mm outer diameter, 14 mm high, 22-400 neck (U03).
- M02: The reaction torque of 1.0 N*m is held by friction on two silicone pads (coefficient 0.6, estimate).
- M03: Balance housing 210 x 450 mm and chamber geometry as the XPR204 data sheet; heights of the housing are estimated.
- M03: The balance can be fitted with a made top panel and a raised pan pedestal.
- M04: Mixer dimensions as listed by retailers; the two-beam ratio is an estimate for this cell.
- M05: Single phase 220 V 60 Hz is available at the bench with at least 16 A.

- M01 (open): Peak power and rest pose are taken from the robot record; the maker's exact folded height is not checked here.
- M01 (open): Rack geometry (U09).
- M02 (open): Torque value for a leak-tight cap (U04) and cap size (U03) are estimates.
- M02 (open): Whether the 15-degree nozzle offset is enough to clear the cap held by the chuck over the open vial is a CAD check.
- M02 (open): The boat pours from above the vial rim, not from inside the mouth: some powder may miss the 17.5 mm mouth and fall on the nest tray; the pour height (10 mm above the rim, spout tip over the mouth centre) and the residue in the nest tray are to be checked on the real device.
- M03 (open): Top aperture and powered doors of the chosen balance (U06).
- M03 (open): Dose accuracy with the three powders (U02).
- M03 (open): Boat size and spout (U07).
- M04 (open): Stirring speed, number of rounds and ratio threshold (U10).
- M05 (open): Component models are candidates; sizes of the enclosure and parts are estimates.

## Evidence

| id | kind | title | read | where | what was taken from it |
|---|---|---|---|---|---|
| E01 | paper | A Flexible Funnel-Shaped Robotic Hand with an Integrated Single-Sheet Valve for Milligram-Scale Powder Handling | abstract | https://arxiv.org/html/2512.07091v1 | Closed-loop gravimetric powder dosing with a balance feedback: 80 % of trials within +/-2 mg for targets of 20 mg to 3 g, worst error about 20 mg, about 10 s per step (settling of the balance); direct PID failed at 3 g. Other powders, a valve hand and not a vial: shows the loop, not our doser. |
| E02 | paper | Autonomous biomimetic solid dispensing using a dual-arm robotic manipulator | abstract | https://pubs.rsc.org/en/content/articlelanding/2023/DD/D3DD00075C | Spatula-and-balance dispensing by a dual-arm robot reaches an accuracy as low as 2 mg and resets and dispenses again if the mass exceeds the tolerance; needs spatulas and two arms. |
| E03 | catalogue | METTLER TOLEDO XPR Analytical Balances - Technical Specifications (data sheet 30476764A) | full text | https://cdn.shopify.com/s/files/1/0489/6990/8374/files/XPR204_Spec_Sheet.pdf | XPR204: 220 g, readability 0.1 mg, repeatability 0.05 mg (typ. 0.04 mg), minimum weight (U = 1 %) 8.2 mg, settling 1.5 s, pan 78 x 73 mm, draft shield (chamber) 160 x 137 x 235 mm; XPR205DR: 0.1/0.01 mg, minimum weight 1.4 mg. |
| E04 | catalogue | Tecan Cavro XLP 6000 syringe pump (specifications as listed by Labwrench) | page | https://www.labwrench.com/equipment/14621/tecan-cavro-xlp-6000-pump | Syringes 50 uL to 25 mL (10 mL in range); accuracy <= 0.5 % and precision 0.05 % CV at full stroke with water at 23 C (500 uL and larger); 24 V DC, 1 A peak; 2.56 x 4.76 x 10 in; wetted FEP and PCTFE; RS-232/RS-485/CAN. |
| E05 | page | PAL DeCapper (CTC Analytics) on SelectScience | page | https://www.selectscience.net/product/pal-decapper | Opens and closes 2, 10 and 20 mL screw-cap vials with a defined torque; no torque value, no dimensions, made to work with an autosampler (not given as stand-alone). |
| E06 | paper | Automated solubility screening platform using computer vision (HeinSight, iScience 2021) | abstract | https://pmc.ncbi.nlm.nih.gov/articles/PMC7921605 | Dissolution is judged from brightness (turbidity proxy) of a region of the vial against a pure-solvent reference; works for near-white solids in clear solvents; stir bar and 1 mL pump, HPLC vials; light changes and solid on the wall disturb it. |
| E07 | manual | METTLER TOLEDO Quantos - Operating Instructions (11781172K, May 2013), section 5.3.2 | full text | https://www.mt.com/content/dam/product_organizations/laboratory_weighing/quantos/documentation/en/OI_Quantos_11781172K_EN_May2013.pdf | A Quantos dosing head is filled by unscrewing its own powder container from the head and filling powder in; the head is then installed on the instrument and holds the substance data on an RFID chip: the powder must leave its vial and enter a head. |
