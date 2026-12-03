import 'dart:convert';

import 'package:flutter/services.dart' show rootBundle;

class AllowedCommand {
  AllowedCommand(this.key, Map<String, dynamic> j)
    : description = j['description'] as String? ?? key,
      openUrl = j['type'] == 'openUrl' ? Uri.parse(j['url'] as String) : null,
      executable = (j['executable'] as String?) ?? '',
      fixedArgs = List<String>.from(
        (j['fixedArgs'] as List<Object?>?) ?? const <Object?>[],
      ),
      allowExtraArgs = j['allowExtraArgs'] == true,
      extraArgPattern = _compileAnchored(j['extraArgPattern'] as String?),
      maxExtraArgs = (j['maxExtraArgs'] ?? 0) as int;
  static RegExp? _compileAnchored(String? raw) {
    if (raw == null || raw.isEmpty) return null;
final anchored = (raw.startsWith('^') && raw.endsWith(r'$')) ? raw : '^(?:$raw)\$';
return RegExp(anchored);
  }
  
  final String key;
  final String description;
  final String executable;

  /// Fixed URL for type=openUrl commands. Opened with the OS URL API, never a shell, never remote-supplied.
  final Uri? openUrl;

  /// True for commands that open a fixed URL (type=openUrl).
  bool get isUrl => openUrl != null;

  final List<String> fixedArgs;
  final bool allowExtraArgs;
  final RegExp? extraArgPattern;
  final int maxExtraArgs;

  /// Returns an error message, or null if the extra args are acceptable.
  String? validateArgs(List<String> args) {
    if (args.isEmpty) return null;
    if (!allowExtraArgs) return 'This command does not accept arguments';
    if (args.length > maxExtraArgs) return 'Too many arguments';
    final p = extraArgPattern;
    if (p != null && !args.every(p.hasMatch)) {
      return 'Argument rejected by pattern';
    }
    return null;
  }
}

class Allowlist {
  Allowlist(this.commands);
  final Map<String, AllowedCommand> commands;

  static Future<Allowlist> load() async {
    final raw = jsonDecode(
      await rootBundle.loadString('assets/allowlist.json'),
    ) as Map<String, dynamic>;
    final cmds = (raw['commands'] as Map<String, dynamic>).map(
      (k, v) => MapEntry(k, AllowedCommand(k, v as Map<String, dynamic>)),
    );
    return Allowlist(cmds);
  }

  AllowedCommand? lookup(String key) => commands[key];
}
