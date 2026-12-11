// 客户端静态检查：启用JavaScript和Vue规则，格式交给Prettier，声明小程序全局API。
import js from '@eslint/js';
import vue from 'eslint-plugin-vue';
import prettier from 'eslint-config-prettier';
import globals from 'globals';

export default [
  { ignores: ['**/dist/**', '**/unpackage/**', '**/node_modules/**'] },
  js.configs.recommended,
  ...vue.configs['flat/recommended'],
  {
    files: ['src/**/*.{js,vue}'],
    languageOptions: {
      globals: {
        uni: 'readonly',
        wx: 'readonly',
        getCurrentPages: 'readonly',
        Component: 'readonly',
        console: 'readonly',
        setTimeout: 'readonly',
        clearTimeout: 'readonly',
      },
    },
    rules: {
      'no-console': 'error',
      'no-debugger': 'error',
      'vue/multi-word-component-names': ['error', { ignores: ['App', 'index'] }],
    },
  },
  {
    files: ['*.js', 'tests/**/*.mjs'],
    languageOptions: { globals: globals.node },
  },
  prettier,
];
