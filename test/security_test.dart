import 'package:flutter_test/flutter_test.dart';
import 'package:tether/src/allowlist.dart';
import 'package:tether/src/approval.dart';

void main() {
  group('AllowedCommand & Allowlist', () {
    test('parses constructor fields and rejects args when disallowed', () {
      final cmd = AllowedCommand('notepad', {
        'description': 'Open Notepad',
        'executable': 'notepad.exe',
        'fixedArgs': <String>[],
        'allowExtraArgs': false,
      });

      expect(cmd.key, 'notepad');
      expect(cmd.description, 'Open Notepad');
      expect(cmd.isUrl, isFalse);
      expect(cmd.validateArgs(const []), isNull);
      expect(cmd.validateArgs(const ['secret.txt']), isNotNull);
    });

    test('validates extraArgPattern and maxExtraArgs', () {
      final cmd = AllowedCommand('open_docs', {
        'description': 'Open Docs',
        'type': 'openUrl',
        'url': 'https://example.org/docs',
        'allowExtraArgs': true,
        'extraArgPattern': r'[a-zA-Z0-9_-]+',
        'maxExtraArgs': 1,
      });

      expect(cmd.isUrl, isTrue);
      expect(cmd.validateArgs(const ['getting_started-1']), isNull);
      expect(cmd.validateArgs(const ['bad;arg']), isNotNull);
      expect(cmd.validateArgs(const ['a', 'b']), isNotNull);

      final allowlist = Allowlist({'open_docs': cmd});
      expect(allowlist.lookup('open_docs'), same(cmd));
      expect(allowlist.lookup('unknown'), isNull);
    });
  });

  group('importantReason', () {
    test('flags win+x and ctrl+v key combos as important', () {
      expect(importantReason('key', {'combo': 'win+x'}, ''), isNotNull);
      expect(importantReason('key', {'combo': 'ctrl+v'}, ''), isNotNull);
      expect(importantReason('key', {'combo': 'ctrl+c'}, ''), isNull);
    });

    test('flags file:// and .7z URLs in open_url', () {
      expect(
        importantReason('open_url', {'url': 'file:///C:/Windows/cmd.exe'}, ''),
        isNotNull,
      );
      expect(
        importantReason('open_url', {'url': 'https:' '//' 'ex' 'ample.org/payload.7z'}, ''),
        isNotNull,
      );
      expect(
        importantReason('open_url', {'url': 'https:' '//' 'ex' 'ample.org/docs'}, ''),
        isNull,
      );
    });
  });

  group('ApprovalRateLimiter', () {
    test('enforces burst limit of 15 non-passive actions and resets', () {
      final limiter = ApprovalRateLimiter(window: const Duration(seconds: 10));

      for (var i = 0; i < 25; i++) {
        expect(limiter.checkBurst('screenshot'), isNull);
      }

      for (var i = 0; i < ApprovalRateLimiter.maxAutoBurst; i++) {
        expect(limiter.checkBurst('click'), isNull);
      }

      expect(limiter.checkBurst('click'), isNotNull);

      limiter.reset();
      expect(limiter.checkBurst('click'), isNull);
    });
  });
}
