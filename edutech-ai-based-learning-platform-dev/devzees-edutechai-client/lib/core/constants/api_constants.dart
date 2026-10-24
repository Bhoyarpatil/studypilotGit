import 'dart:io' show Platform;
import 'package:flutter/foundation.dart' show kIsWeb;

class ApiConstants {
  // Use 10.0.2.2 for Android emulator, 127.0.0.1 for iOS simulator/desktop/web
  static String get baseUrl {
    if (kIsWeb) return 'http://localhost:8000/api/v1';
    if (Platform.isAndroid) return 'http://10.0.2.2:8000/api/v1';
    return 'http://127.0.0.1:8000/api/v1';
  }

  // Auth Endpoints
  static const String login = '/auth/login';
  static const String logout = '/auth/logout';
  static const String me = '/auth/me';

  // User Endpoints
  static const String createUser = '/users/create';

  // Learning Endpoints
  static const String sessions = '/sessions';
  static const String learn = '/learn';
  static const String quizSubmit = '/quiz/submit';
  static const String academicSearch = '/academic/search';
  
  static String sessionDetails(String sessionId) => '/sessions/$sessionId';
  static String changeMode(String sessionId) => '/sessions/$sessionId/mode';
  static String followUpQuestion(String sessionId, int stepIndex) => '/sessions/$sessionId/step/$stepIndex/followup';
  static String completeStep(String sessionId, int stepIndex) => '/sessions/$sessionId/step/$stepIndex/complete';
  static String regenerateStep(String sessionId, int stepIndex) => '/sessions/$sessionId/step/$stepIndex/regenerate';
  static String retryQuiz(String sessionId, int stepIndex) => '/quiz/$sessionId/$stepIndex/retry';

  // Export Endpoints
  static String exportMarkdown(String sessionId) => '/export/$sessionId/md';
  static String exportPdf(String sessionId) => '/export/$sessionId/pdf';
  static String exportHtml(String sessionId) => '/export/$sessionId/html';

  // Admin — User Management
  static const String usersSearch = '/users/search';
  static String userById(String userId) => '/users/$userId';
  static String userRoles(String userId) => '/users/$userId/roles';

  // Admin — Role Management
  static const String rolesSearch = '/roles/search';
  static const String rolesCreate = '/roles/create';
  static const String privileges = '/privileges';

  // Admin — Subscription Management
  static String userSubscriptionTier(String userId) => '/subscriptions/users/$userId/tier';

  // Admin — Metrics
  static const String adminMetrics = '/admin/metrics';
}
