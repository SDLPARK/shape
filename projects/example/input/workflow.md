# Workflow input: vial capping, solvent and powder dispensing, stirring and return to storage

## 1. Experimental workflow (required)

Goal: prepare a solution of a set concentration in a capped vial by adding solvent and a weighed mass of powder and stirring. No person touches the vials during a batch.

Steps, repeated for each vial:
1. Uncapping: remove the screw cap from an empty, capped vial and keep the cap for the same vial.
2. Solvent dispensing: add a target volume of solvent to the open vial.
3. Powder weighing: weigh out a target mass of powder and record the mass.
4. Powder addition: put all of the weighed powder into the vial that holds the solvent.
5. Capping: screw the cap back onto the vial.
6. Stirring: stir the capped vial until the powder is dissolved.
7. Return to storage: when the stirring is finished, put the capped vial back into the storage rack, into the place it was taken from.

A batch starts with the empty, capped vials in the storage rack and ends with the same vials, filled and capped, back in their places in the storage rack.

Samples and containers:
- Solvent: ethanol. 10.0 mL per vial, within ±1 %.
- Powder: a non-hazardous powder that dissolves in ethanol at every target mass below. The material is not decided. Propose it and give the basis (published work, standards or supplier data).
- Powder mass: each vial has its own target, 0.10 to 1.50 g, within ±1 % of the target or ±2 mg, whichever is larger.
- Stirring: the stirring method, the speed and the time are not decided. Propose them and give the basis. Propose also how to check that the powder is dissolved.
- Vial: 20 mL glass vial with a screw cap, about 28 mm outer diameter and 61 mm high without the cap. The vials arrive empty and capped in a storage rack with one place per vial; the finished vials go back into the same rack.
- Capping: the closing torque is not decided. Propose it and give the basis. A capped vial must not leak during stirring.
- One batch: 4 vials.

## 2. Installation space (required)

- One flat, level lab bench top. Usable area 1500 mm wide and 900 mm deep.
- Height limit 900 mm above the bench top (a shelf is above).
- The back edge is against a wall. A person can reach in from the front only.
- No obstacles, slope or steps inside the area.
- All modules and the robot arm base sit inside this area, and no moving part leaves it.

## 3. Budget (required)

- Upper limit: KRW 100,000,000.
- Covers purchased equipment and parts, fabricated parts and control electronics for the new modules.
- Does not cover the existing robot arm and gripper, the control PC, consumables or labor.

## 4. Power (required)

- Single-phase AC 220 V, 60 Hz.
- At most 3.0 kW for the whole system, including the robot arm.
- Compressed air is available at the bench: one line of dry air at 0.6 MPa. No vacuum or gas line.

## 5. Environment and safety constraints (required)

- Open bench in room air, 20 to 25 °C. No fume hood or glovebox.
- The powder is non-hazardous. Ethanol is flammable: liquid and vapor stay away from ignition sources and hot surfaces, and a vial is open only between uncapping and capping.
- Powder and liquid must not spill onto the bench or reach electrical parts.
- No carry-over between vials.
- People work next to the bench. An emergency stop is reachable from the front, and the operator loads and unloads only while the system is stopped.
- No drain at the bench. Waste liquid and waste powder are collected in closed containers.

## Optional inputs

- Existing equipment: one UFACTORY xArm 6 robot arm with a two-finger electric gripper. It is the only device that moves vials between modules.
- Design preference: as few new modules as possible.
- Manual work allowed: before a batch the operator loads empty capped vials, powder and solvent. After the batch the operator takes the finished vials out of the storage rack and removes the waste. No manual work during a batch.
- Throughput: no fixed cycle time. One batch finishes within 2 h.
- Fabrication: off-the-shelf equipment and parts preferred. Custom parts by 3D printing or simple machining of aluminum plate.
- Out of scope: control software and scheduling.
