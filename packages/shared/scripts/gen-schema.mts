import { mkdir, writeFile } from "node:fs/promises";
import { z } from "zod";
import { SCHEMAS } from "../src/registry";

const outDir = new URL("../schema/", import.meta.url);
await mkdir(outDir, { recursive: true });

await Promise.all(
  Object.entries(SCHEMAS).map(([name, schema]) =>
    writeFile(
      new URL(`${name}.json`, outDir),
      JSON.stringify(z.toJSONSchema(schema, { target: "draft-2020-12" }), null, 2) + "\n"
    )
  )
);
