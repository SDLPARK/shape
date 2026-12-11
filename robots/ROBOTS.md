# Robots with models from their makers

These robot arms and mobile robots are used as their makers publish them and are never redrawn. Each `<id>/robot.json` has the facts about that robot and the source of every file and number; `usd` is its model in Isaac Sim. The makers' files (`<id>/urdf/`) are not kept in the repository: `robot.json` names the repository and the commit they come from, and `python robots/add_robot.py fetch <id>` gets them. A robot that is not here is added from its maker's URDF with `python robots/add_robot.py new` (see the robots page of the documentation).

The planner of this flow lets a gripper hold a part in two ways: from above (the gripper comes straight down over the part) or from the side (the gripper lies level, its body beside the part). The sizes above are for the grip from above; from the side the same body lies level beside the part.

## Robot arms

franka_fr3 | Franka Robotics Franka Research 3 | 7 axes | reach 855 mm | payload 3 kg | mass 17.8 kg | base outline 190 x 226 mm, four drill holes with a diameter of 9 mm, M8 screws (drawing: 160 apart at the front, 80 at the rear, rows 127 apart) | files: urdf yes, usd yes, motion no | gripper: Franka Hand
ufactory_xarm6 | UFACTORY xArm 6 | 6 axes | reach 700 mm | payload 5 kg | mass 12.5 kg | base round Ø126 mm, 5 x M5 (drawing: 5xØ5.5 arm fixing holes on Ø110) | files: urdf xacro, usd yes, cad yes | gripper: xArm Gripper, opens 0 to 84 mm; outer size around a part w mm wide that it grips from above (measured on the maker's model): fingers (w + 53) mm along the closing direction x 34 mm across, from 4 mm below the grasp line to 30 mm above it; linkage and body (145 + 0.45 w) mm x 77 mm from there up to 195 mm above the grasp line; it grips with the middle of its pad faces (30 mm up the fingers from the grasp line) 15 mm below the part's top, at half height for a part 30 mm high or lower, so the grasp line lies up to 15 mm lower than that (30 mm below the top of a tall part), never past the part's bottom
ur_ur5e | Universal Robots UR5e | 6 axes | reach 850 mm | payload 5 kg | mass 20.6 kg | base round Ø149 mm, 4 x Ø 8.4 on Ø 132 (drawing); manual: four 8.8 strength, 8.5 mm bolts and four M8 mounting holes | files: urdf yes, usd yes, motion yes | gripper: Robotiq 2F-85

## Grippers

An arm carries the gripper its line names; `asset.gripper` puts one of these on it instead.

robotiq_2f85 | Robotiq 2F-85 | parallel | opening 0 to 85 mm | force 235 N | mass 0.925 kg | files: urdf yes, usd yes, motion yes
