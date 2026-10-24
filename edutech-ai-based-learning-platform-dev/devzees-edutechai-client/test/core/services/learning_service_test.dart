import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
import 'package:dio/dio.dart';
import 'package:devzees_edutechai_client/core/services/learning_service.dart';


class MockHttpClientAdapter implements HttpClientAdapter {
  final Map<String, dynamic> responseData;
  RequestOptions? lastRequestOptions;

  MockHttpClientAdapter(this.responseData);

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    lastRequestOptions = options;
    return ResponseBody.fromString(
      jsonEncode(responseData),
      200,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  group('LearningService Serialization Tests', () {
    late Dio dio;
    late MockHttpClientAdapter adapter;
    late LearningService learningService;

    const mockResponse = {
      'session_id': '123',
      'topic': 'Test',
      'learning_mode': 'bite_sized',
      'student_level': 'general',
      'created_at': '2026-10-10T10:00:00Z',
      'steps': [],
      'current_step_index': 0,
      'xp_earned': 0,
      'steps_completed': 0,
      'conversation_history': []
    };

    setUp(() {
      dio = Dio();
      adapter = MockHttpClientAdapter(mockResponse);
      dio.httpClientAdapter = adapter;
      learningService = LearningService(dio);
    });

    test('serializes General Curious strictly to general', () async {
      final response = await learningService.startJourney(
        topic: 'Physics',
        mode: 'Bite-Sized ⚡',
        level: 'General Curious 💡',
      );

      expect(response.sessionId, '123');
      expect(adapter.lastRequestOptions?.data['learning_mode'], 'bite_sized');
      expect(adapter.lastRequestOptions?.data['student_level'], 'general');
    });

    test('serializes all modes and levels correctly', () async {
      final matrix = {
        'Middle School 🏫': 'middle_school',
        'High School 🎒': 'high_school',
        'Undergraduate 🏛️': 'undergraduate',
        'Graduate 🎓': 'graduate',
        'General Curious 💡': 'general',
      };
      
      final modes = {
        'Bite-Sized ⚡': 'bite_sized',
        'Visual 🎬': 'visual',
        'Deep Dive 🔬': 'deep_dive',
      };

      for (var modeEntry in modes.entries) {
        for (var levelEntry in matrix.entries) {
          await learningService.startJourney(
            topic: 'Physics',
            mode: modeEntry.key,
            level: levelEntry.key,
          );
          
          expect(adapter.lastRequestOptions?.data['learning_mode'], modeEntry.value);
          expect(adapter.lastRequestOptions?.data['student_level'], levelEntry.value);
        }
      }
    });
  });
}

