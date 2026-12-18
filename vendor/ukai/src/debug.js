// The switch for the console logs ("[surasura] ..."): on while developing. tools/pack.js writes `false` here in the
// store zip. A page that does not load this file logs nothing (undefined is off). Never loaded in the MAIN world, where
// the page's own scripts could read or set it: the files there have a `const DEBUG` of their own.
self.UKAI_DEBUG = false;
