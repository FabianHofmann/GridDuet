/** Lets Node find modules like Vite does, without `.ts` at the end of an import. */
import { registerHooks } from "node:module";

registerHooks({
  resolve(specifier, context, next) {
    const isBare = specifier.startsWith(".") && !/\.[a-z]+$/.test(specifier);
    return next(isBare ? `${specifier}.ts` : specifier, context);
  },
});
