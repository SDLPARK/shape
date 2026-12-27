Use 3D Builds. SHAPE, a program on this computer, draws parts with the CAD engine of 3D Builds and needs its files once, from my own account. Design nothing and change nothing; do only this:

1. Read the instructions of Anthropic's 3D Builds type (describe_type, slug 8cb0ad20-41d2-4cbc-a6e0-5db7842d7614) and note the SHA-256 they give for cli.mjs.
2. Make an artifact of that type with create_from_type, titled "SHAPE engine". If I have one of that title already, take it, unless its
   cli-files.txt (step 3) gives another SHA-256 for cli.mjs: then make a new one. Leave my other artifacts alone.
3. Save its files with read_file and `paths`. First artifact-type/cli-files.txt: it lists the files. Then the others it lists, except those under solver/ and physics/. A file over 1 MB goes in a call of its own; the small ones go together.
4. Run this one command, with the folder "artifact-type" that now holds the saved files and the SHA-256 of step 1:
   {command} "<folder>" <sha256>
   If it names files that are missing or wrong, save those again and run it again. Do not work around it.
5. When it prints "ready", tell me in one sentence, in my language, that I can go back to SHAPE.
