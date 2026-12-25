// Jest's own jsdom package is tied to an old jsdom with a known vulnerability.
import { TextDecoder, TextEncoder } from "node:util";

import BaseEnvironment from "@jest/environment-jsdom-abstract";
import * as jsdom from "jsdom";

export default class Environment extends BaseEnvironment {
  constructor(config, context) {
    super(config, context, jsdom);
    // jsdom leaves these out, and every browser has them.
    Object.assign(this.global, { TextDecoder, TextEncoder });
  }
}
