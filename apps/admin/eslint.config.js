// 后台静态检查：使用 JavaScript、Vue 和 Prettier 共识规则。
import js from '@eslint/js';
import vue from 'eslint-plugin-vue';
import prettier from 'eslint-config-prettier';
import globals from 'globals';

export default [
  { ignores: ['dist/**', 'dist-tourist/**', 'node_modules/**'] },
  js.configs.recommended,
  ...vue.configs['flat/recommended'],
  {
    files: ['src/**/*.{js,vue}', 'tourist/**/*.{js,vue}'],
    ignores: ['tourist/vite.config.js'],
    languageOptions: { globals: globals.browser },
    rules: { 'no-console': 'error', 'no-debugger': 'error' },
  },
  {
    files: ['*.js', 'tests/**/*.mjs', 'tourist/tests/**/*.mjs', 'tourist/vite.config.js'],
    languageOptions: { globals: globals.node },
  },
  prettier,
];
