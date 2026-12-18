project('gtklock-battery-module', 'c', version : '4.0.0', default_options : ['c_std=c11'])
gtk = dependency('gtk+-3.0')
gmodule_export = dependency('gmodule-export-2.0')
shared_library(
  'battery-module',
  files('source.c'),
  name_prefix : '',
  dependencies : [gtk, gmodule_export],
  install : true,
  install_dir : get_option('libdir') / 'gtklock',
)
