/** @type {import("jest").Config} */
export default {
  testEnvironment: "<rootDir>/src/test/environment.js",
  roots: ["<rootDir>/src"],
  setupFilesAfterEnv: ["<rootDir>/src/test/setup.ts"],
  transform: {
    "\\.tsx?$": ["@swc/jest", { jsc: { transform: { react: { runtime: "automatic" } } } }],
  },
  moduleNameMapper: {
    "/apiUrl$": "<rootDir>/src/test/apiUrl.ts",
    "^maplibre-gl$": "<rootDir>/src/test/maplibre.ts",
    "\\.css$": "<rootDir>/src/test/empty.ts",
    "\\?worker&url$": "<rootDir>/src/test/empty.ts",
  },
  restoreMocks: true,
};
