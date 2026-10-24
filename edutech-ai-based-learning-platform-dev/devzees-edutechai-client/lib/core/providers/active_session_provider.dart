import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../data/models/learning/session_model.dart';
import '../../data/models/learning/session_response.dart';
import '../../data/models/learning/milestone_step.dart';
import '../../data/models/learning/quiz_result.dart';
import 'learning_provider.dart';
import '../services/learning_service.dart';
import '../services/learning_websocket_service.dart';
import 'gamification_provider.dart';

final learningWebSocketServiceProvider = Provider<LearningWebSocketService>((ref) {
  final service = LearningWebSocketService();
  ref.onDispose(() => service.disconnect());
  return service;
});

class ActiveSessionState {
  final SessionResponse? session;
  final int activeStepIndex;
  final bool isLoading;
  final bool isSynthesizing;
  final String? error;

  ActiveSessionState({
    this.session,
    this.activeStepIndex = 0,
    this.isLoading = false,
    this.isSynthesizing = false,
    this.error,
  });

  ActiveSessionState copyWith({
    SessionResponse? session,
    bool clearSession = false,
    int? activeStepIndex,
    bool? isLoading,
    bool? isSynthesizing,
    String? error,
    bool clearError = false,
  }) {
    return ActiveSessionState(
      session: clearSession ? null : (session ?? this.session),
      activeStepIndex: activeStepIndex ?? this.activeStepIndex,
      isLoading: isLoading ?? this.isLoading,
      isSynthesizing: isSynthesizing ?? this.isSynthesizing,
      error: clearError ? null : (error ?? this.error),
    );
  }
}

class ActiveSessionNotifier extends Notifier<ActiveSessionState> {
  late LearningService _service;
  late LearningWebSocketService _wsService;

  // ─── Performance & Render Timing Stopwatches ────────────────────────
  final Stopwatch _stepTotalStopwatch = Stopwatch();
  final Stopwatch _backendStopwatch = Stopwatch();
  final Stopwatch _apiFetchStopwatch = Stopwatch();
  final Stopwatch _uiRenderStopwatch = Stopwatch();

  int _lastBackendMs = 0;
  int _lastApiFetchMs = 0;
  int _currentTrackingStepIndex = 0;
  bool _isStepGenerationActive = false;
  bool _isRegenerating = false;

  @override
  ActiveSessionState build() {
    _service = ref.watch(learningServiceProvider);
    _wsService = ref.watch(learningWebSocketServiceProvider);
    
    // Listen to websocket events
    _wsService.events.listen(_onWebSocketEvent);
    
    return ActiveSessionState();
  }

  void _onWebSocketEvent(Map<String, dynamic> event) {
    final type = event['event_type'];
    final session = state.session;
    if (session == null) return;

    if (type == 'plan') {
      debugPrint('📋 [Client WS] Received "plan" event.');
      if (state.activeStepIndex < session.steps.length) {
        final step = session.steps[state.activeStepIndex];
        if (step.tutorExplanation == null) {
          _currentTrackingStepIndex = state.activeStepIndex;
          if (!_stepTotalStopwatch.isRunning) {
            _stepTotalStopwatch.reset();
            _stepTotalStopwatch.start();
          }
          _backendStopwatch.reset();
          _backendStopwatch.start();
          _isStepGenerationActive = true;

          debugPrint('🚀 [Client] Triggering backend agents for Step $_currentTrackingStepIndex (loader displayed)...');
          
          // Only show the massive full-screen neural loader for the very first step of a new journey.
          // For all other steps (e.g. regenerating), use the seamless inline workspace loader.
          final isBrandNewJourney = state.activeStepIndex == 0 && session.stepsCompleted == 0 && !_isRegenerating;
          if (isBrandNewJourney) {
            state = state.copyWith(isLoading: true, isSynthesizing: true);
          }
          
          _wsService.sendStartStep(state.activeStepIndex);
        }
      }
      return;
    }

    if (type == 'status') {
      final statusMsg = event['status'] ?? '';
      debugPrint('⏳ [Client WS] Agent Progress: $statusMsg (+${_backendStopwatch.elapsedMilliseconds}ms)');
      return;
    }

    if (type == 'youtube_clip') {
      final stepIndex = event['step_index'] as int?;
      final clip = event['clip'];
      if (stepIndex != null && clip != null && session.steps.isNotEmpty && stepIndex < session.steps.length) {
        final currentSteps = List<MilestoneStep>.from(session.steps);
        final targetStep = currentSteps[stepIndex];
        final currentVideos = List<dynamic>.from(targetStep.videos ?? []);
        final videoId = clip is Map ? clip['video_id'] : null;
        final exists = currentVideos.any((v) => v is Map && v['video_id'] == videoId);
        if (!exists) {
          currentVideos.add(clip);
          currentSteps[stepIndex] = targetStep.copyWith(videos: currentVideos);
          state = state.copyWith(session: session.copyWith(steps: currentSteps));
          debugPrint('🎬 [Client WS] Added YouTube clip "${clip is Map ? clip['title'] : ''}" to Step $stepIndex (Total: ${currentVideos.length})');
        }
      }
      return;
    }

    if (type == 'academic_paper') {
      final stepIndex = event['step_index'] as int?;
      final paper = event['paper'];
      if (stepIndex != null && paper != null && session.steps.isNotEmpty && stepIndex < session.steps.length) {
        final currentSteps = List<MilestoneStep>.from(session.steps);
        final targetStep = currentSteps[stepIndex];
        final currentPapers = List<dynamic>.from(targetStep.papers ?? []);
        final title = paper is Map ? paper['title'] : null;
        final exists = currentPapers.any((p) => p is Map && p['title'] == title);
        if (!exists) {
          currentPapers.add(paper);
          currentSteps[stepIndex] = targetStep.copyWith(papers: currentPapers);
          state = state.copyWith(session: session.copyWith(steps: currentSteps));
          debugPrint('📄 [Client WS] Added Academic Paper to Step $stepIndex (Total: ${currentPapers.length})');
        }
      }
      return;
    }

    if (type == 'quiz') {
      final stepIndex = event['step_index'] as int?;
      final quizData = event['quiz'];
      final rawQuestions = (quizData is Map && quizData['questions'] is List)
          ? quizData['questions'] as List
          : null;
      if (stepIndex != null && rawQuestions != null && session.steps.isNotEmpty && stepIndex < session.steps.length) {
        final currentSteps = List<MilestoneStep>.from(session.steps);
        final targetStep = currentSteps[stepIndex];
        currentSteps[stepIndex] = targetStep.copyWith(quiz: List<dynamic>.from(rawQuestions));
        state = state.copyWith(session: session.copyWith(steps: currentSteps));
        debugPrint('📝 [Client WS] Added Quiz to Step $stepIndex (${rawQuestions.length} questions)');
      }
      return;
    }

    // Render the UI only when all agents finish their job
    if (type == 'step_complete') {
      _backendStopwatch.stop();
      _isRegenerating = false;
      _lastBackendMs = _backendStopwatch.elapsedMilliseconds;
      debugPrint('✅ [Client WS] "step_complete" received for Step $_currentTrackingStepIndex in ${_lastBackendMs}ms (${(_lastBackendMs / 1000).toStringAsFixed(2)}s). Fetching full session data...');
      loadSession(session.sessionId, fromStepComplete: true, silent: true);
      return;
    }

    if (type == 'xp_update') {
      final xpEarned = event['xp_earned'] as int? ?? 0;
      final totalXp = event['total_xp'] as int? ?? session.xpEarned;
      final newLevel = event['level'] as int? ?? GamificationUtils.calculateLevel(totalXp);
      final levelTitle = event['level_title'] as String? ?? GamificationUtils.getLevelTitle(newLevel);
      
      debugPrint('🌟 [Client WS] XP Update: +$xpEarned XP (Total: $totalXp) - $levelTitle (Lvl $newLevel)');
      
      final oldLevel = GamificationUtils.calculateLevel(session.xpEarned);
      
      // Update the local session state with the new XP
      final updatedSession = session.copyWith(
        xpEarned: totalXp,
      );
      state = state.copyWith(session: updatedSession);
      
      // Only trigger celebration if level actually increased
      if (newLevel > oldLevel) {
        ref.read(gamificationEventProvider.notifier).triggerEvent(
          xpEarned: xpEarned,
          totalXp: totalXp,
          level: newLevel,
          levelTitle: levelTitle,
        );
      }
      return;
    }

    if (type == 'error') {
      final msg = event['message']?.toString() ?? 'An error occurred during step processing.';
      debugPrint('❌ [Client WS] Error event received: $msg');
      _backendStopwatch.stop();
      _stepTotalStopwatch.stop();
      _isStepGenerationActive = false;
      _isRegenerating = false;
      state = state.copyWith(
        isLoading: false,
        isSynthesizing: false,
        error: msg,
      );
      return;
    }
  }

  Future<void> startNewSession({
    required String topic,
    required String mode,
    required String level,
  }) async {
    debugPrint('━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━');
    debugPrint('🚀 [Client] Starting new journey for "$topic" ($mode, $level)...');
    _stepTotalStopwatch.reset();
    _stepTotalStopwatch.start();
    _isStepGenerationActive = true;
    _currentTrackingStepIndex = 0;

    state = state.copyWith(
      clearSession: true,
      activeStepIndex: 0,
      isLoading: true,
      isSynthesizing: true,
      clearError: true,
    );
    try {
      final journeyApiWatch = Stopwatch()..start();
      final response = await _service.startJourney(topic: topic, mode: mode, level: level);
      journeyApiWatch.stop();
      debugPrint('📋 [Client API] Orchestrator milestone plan created in ${journeyApiWatch.elapsedMilliseconds}ms (${(journeyApiWatch.elapsedMilliseconds / 1000).toStringAsFixed(2)}s). Total steps: ${response.steps.length}');

      state = state.copyWith(
        session: response,
        activeStepIndex: 0,
        isLoading: true,
        isSynthesizing: true, // Keep neural loader visible while step 0 agents run
      );
      
      // Prepend to sessionsProvider immediately so history sidebar & recent journeys update in real time
      ref.read(sessionsProvider.notifier).prependSession(
        SessionModel(
          sessionId: response.sessionId,
          topic: response.topic,
          learningMode: response.learningMode,
          studentLevel: response.studentLevel,
          isComplete: false,
          stepsCompleted: response.stepsCompleted,
          totalSteps: response.steps.length,
          xpEarned: response.xpEarned,
          createdAt: response.createdAt,
        ),
      );

      // Connect to WebSocket and start the first step automatically via plan event
      _wsService.connect(response.sessionId);
    } catch (e) {
      _isStepGenerationActive = false;
      _stepTotalStopwatch.stop();
      state = state.copyWith(isLoading: false, isSynthesizing: false, error: e.toString());
      rethrow;
    }
  }

  Future<QuizResult?> submitStepQuiz(int stepIndex, Map<int, String> answers) async {
    final session = state.session;
    if (session == null) return null;
    
    state = state.copyWith(clearError: true);
    try {
      final quizWatch = Stopwatch()..start();
      final result = await _service.submitQuiz(session.sessionId, stepIndex, answers);
      quizWatch.stop();
      debugPrint('📝 [Client API] Quiz evaluated in ${quizWatch.elapsedMilliseconds}ms. Awarded XP: ${result.xpEarned}');
      
      final oldLevel = GamificationUtils.calculateLevel(session.xpEarned);
      final totalXp = session.xpEarned + result.xpEarned;
      final newLevel = GamificationUtils.calculateLevel(totalXp);
      final leveledUp = newLevel > oldLevel;

      // Update session XP and step quiz score/answers locally
      final updatedSteps = List<MilestoneStep>.from(session.steps);
      if (stepIndex >= 0 && stepIndex < updatedSteps.length) {
        final currentStep = updatedSteps[stepIndex];
        final stringKeyAnswers = answers.map((k, v) => MapEntry(k.toString(), v));
        updatedSteps[stepIndex] = currentStep.copyWith(
          quizScore: result.score,
          userAnswers: stringKeyAnswers,
          userFullAnswers: stringKeyAnswers,
        );
      }

      final updatedSession = session.copyWith(
        xpEarned: totalXp,
        steps: updatedSteps,
      );
      
      _uiRenderStopwatch.reset();
      _uiRenderStopwatch.start();

      state = state.copyWith(
        session: updatedSession,
      );

      // Sync progress with learning history list
      ref.read(sessionsProvider.notifier).updateSessionProgress(
        sessionId: session.sessionId,
        stepsCompleted: updatedSession.stepsCompleted,
        xpEarned: updatedSession.xpEarned,
      );

      // Instant level-up celebration trigger for quiz submit
      if (leveledUp) {
        final levelTitle = GamificationUtils.getLevelTitle(newLevel);
        ref.read(gamificationEventProvider.notifier).triggerEvent(
          xpEarned: result.xpEarned,
          totalXp: totalXp,
          level: newLevel,
          levelTitle: levelTitle,
        );
      }

      WidgetsBinding.instance.addPostFrameCallback((_) {
        _uiRenderStopwatch.stop();
        debugPrint('🎨 [Client UI] Quiz results rendered to screen in ${_uiRenderStopwatch.elapsedMilliseconds}ms');
      });

      return result;
    } catch (e) {
      state = state.copyWith(error: e.toString());
      return null;
    }
  }

  Future<bool> markStepComplete(int stepIndex) async {
    final session = state.session;
    if (session == null) return false;
    
    state = state.copyWith(clearError: true);
    try {
      final oldLevel = GamificationUtils.calculateLevel(session.xpEarned);
      final data = await _service.completeStep(session.sessionId, stepIndex);
      
      // Update XP locally
      final awardedXp = data['xp_earned'] as int? ?? 0;
      final totalXp = data['total_xp'] as int? ?? (session.xpEarned + awardedXp);
      final newLevel = GamificationUtils.calculateLevel(totalXp);
      final bool leveledUp = newLevel > oldLevel;

      final nextStepIdx = data['next_step_index'] as int? ?? session.currentStepIndex;
      final newStepsCompleted = (session.stepsCompleted + 1).clamp(0, session.steps.length);

      final updatedSteps = List<MilestoneStep>.from(session.steps);
      if (stepIndex >= 0 && stepIndex < updatedSteps.length) {
        final currentStep = updatedSteps[stepIndex];
        updatedSteps[stepIndex] = currentStep.copyWith(
          status: 'complete',
        );
      }

      final updatedSession = session.copyWith(
        xpEarned: totalXp,
        stepsCompleted: newStepsCompleted,
        currentStepIndex: nextStepIdx,
        steps: updatedSteps,
      );
      
      state = state.copyWith(
        session: updatedSession,
      );

      // Sync progress with learning history list
      ref.read(sessionsProvider.notifier).updateSessionProgress(
        sessionId: session.sessionId,
        stepsCompleted: updatedSession.stepsCompleted,
        xpEarned: updatedSession.xpEarned,
        isComplete: updatedSession.stepsCompleted >= updatedSession.steps.length,
      );

      if (leveledUp) {
        final levelTitle = GamificationUtils.getLevelTitle(newLevel);
        ref.read(gamificationEventProvider.notifier).triggerEvent(
          xpEarned: awardedXp,
          totalXp: totalXp,
          level: newLevel,
          levelTitle: levelTitle,
        );
      }

      return leveledUp;
    } catch (e) {
      state = state.copyWith(error: e.toString());
      return false;
    }
  }

  /// Completes the current step, pauses if a level-up celebration is shown,
  /// and advances to the next step once the celebration modal is dismissed.
  /// If completing the final step, triggers the Journey Complete celebration!
  Future<void> completeAndAdvanceStep(int stepIndex) async {
    final session = state.session;
    if (session == null) return;

    bool leveledUp = false;
    final currentStep = session.steps[stepIndex];
    if (currentStep.status != 'complete') {
      leveledUp = await markStepComplete(stepIndex);
    } else {
      debugPrint('⏭️ [Client] Step $stepIndex is already complete. Skipping completion API call.');
    }

    // If level-up occurred or celebration overlay is active, wait for user to dismiss
    final gamificationNotifier = ref.read(gamificationEventProvider.notifier);
    if (leveledUp || gamificationNotifier.isCelebrating) {
      await gamificationNotifier.onDismissed;
    }

    final updatedSession = state.session;
    if (updatedSession == null) return;

    final bool isLastStep = stepIndex >= updatedSession.steps.length - 1;

    if (isLastStep) {
      // 1. Optimistic completion: ensure all steps are marked complete in local state
      final completedSteps = updatedSession.steps.map((s) => s.copyWith(status: 'complete')).toList();
      final fullyCompletedSession = updatedSession.copyWith(
        stepsCompleted: updatedSession.steps.length,
        steps: completedSteps,
      );
      state = state.copyWith(session: fullyCompletedSession);

      // Sync progress with learning history list
      ref.read(sessionsProvider.notifier).updateSessionProgress(
        sessionId: updatedSession.sessionId,
        stepsCompleted: updatedSession.steps.length,
        xpEarned: fullyCompletedSession.xpEarned,
        isComplete: true,
      );

      // Calculate average quiz score across steps
      double totalScore = 0.0;
      int quizCount = 0;
      for (final s in updatedSession.steps) {
        if (s.quizScore != null) {
          totalScore += s.quizScore!;
          quizCount++;
        }
      }
      final avgScore = quizCount > 0 ? (totalScore / quizCount) : null;

      ref.read(journeyCompleteProvider.notifier).triggerEvent(
        sessionId: updatedSession.sessionId,
        topic: updatedSession.topic,
        totalSteps: updatedSession.steps.length,
        totalXp: updatedSession.xpEarned,
        bonusXp: 100,
        averageQuizScore: avgScore,
      );

      // 2. Fire silent background sync immediately while celebration modal is animating
      loadSession(updatedSession.sessionId, silent: true);
      return;
    }

    // Now transition to the next step (triggers NeuralInferenceLoader if ungenerated)
    setActiveStep(stepIndex + 1);
  }

  /// Displays the Journey Complete celebration modal with summary metrics and stats.
  /// Used in Review Mode when the student taps "Journey Completed" or "View Summary".
  void showJourneySummary() {
    final session = state.session;
    if (session == null || session.steps.isEmpty) return;

    double totalScore = 0.0;
    int quizCount = 0;
    for (final s in session.steps) {
      if (s.quizScore != null) {
        totalScore += s.quizScore!;
        quizCount++;
      }
    }
    final avgScore = quizCount > 0 ? (totalScore / quizCount) : null;

    ref.read(journeyCompleteProvider.notifier).triggerEvent(
      sessionId: session.sessionId,
      topic: session.topic,
      totalSteps: session.steps.length,
      totalXp: session.xpEarned,
      bonusXp: 0,
      averageQuizScore: avgScore,
    );
  }

  /// Failsafe invoked when the Journey Complete celebration is dismissed.
  /// Locks local state into the completed review mode and triggers a silent sync.
  void ensureJourneyCompleted() {
    final session = state.session;
    if (session == null || session.steps.isEmpty) return;

    final completedSteps = session.steps.map((s) => s.copyWith(status: 'complete')).toList();
    final fullyCompletedSession = session.copyWith(
      stepsCompleted: session.steps.length,
      steps: completedSteps,
    );
    state = state.copyWith(session: fullyCompletedSession);

    // Sync progress with learning history list
    ref.read(sessionsProvider.notifier).updateSessionProgress(
      sessionId: session.sessionId,
      stepsCompleted: session.steps.length,
      xpEarned: fullyCompletedSession.xpEarned,
      isComplete: true,
    );

    // Reconcile with server silently in background
    loadSession(session.sessionId, silent: true);
  }

  /// Regenerates the content for a specific step.
  Future<void> regenerateCurrentStep(int stepIndex) async {
    final session = state.session;
    if (session == null || stepIndex < 0 || stepIndex >= session.steps.length) return;

    _isRegenerating = true;

    // 1. Trigger backend API
    try {
      await _service.regenerateStep(session.sessionId, stepIndex);
    } catch (e) {
      _isRegenerating = false;
      debugPrint('Failed to trigger regeneration on backend: $e');
      return;
    }

    // 2. Optimistic update: clear step content to show loading state
    final currentStep = session.steps[stepIndex];
    final clearedStep = currentStep.copyWith(
      tutorExplanation: null,
      socraticQuestions: [],
      quiz: [],
      quizScore: null,
      userAnswers: {},
      userFullAnswers: {},
      followUpCount: 0,
    );

    final updatedSteps = List<MilestoneStep>.from(session.steps)..[stepIndex] = clearedStep;
    final updatedSession = session.copyWith(steps: updatedSteps);
    
    state = state.copyWith(session: updatedSession);
    
    // 3. Re-fetch session to poll for newly generated content
    loadSession(session.sessionId, silent: true);

    // 4. Trigger the backend agents to start generating the cleared step
    if (!_wsService.isConnected) {
      debugPrint('Reconnecting WebSocket for regeneration...');
      _wsService.connect(session.sessionId);
    }
    _wsService.sendStartStep(stepIndex);
  }

  /// Retries generating the comprehension quiz for a specific step without wiping existing content.
  Future<bool> retryQuizForStep(int stepIndex) async {
    final session = state.session;
    if (session == null || stepIndex < 0 || stepIndex >= session.steps.length) return false;

    state = state.copyWith(clearError: true);
    try {
      final quizResponse = await _service.retryQuiz(session.sessionId, stepIndex);
      final rawQuestions = quizResponse['questions'] as List? ?? [];
      if (rawQuestions.isNotEmpty) {
        final currentSteps = List<MilestoneStep>.from(session.steps);
        final targetStep = currentSteps[stepIndex];
        currentSteps[stepIndex] = targetStep.copyWith(quiz: List<dynamic>.from(rawQuestions));
        state = state.copyWith(session: session.copyWith(steps: currentSteps));
        debugPrint('📝 [Client API] Retried Quiz for Step $stepIndex (${rawQuestions.length} questions)');
        return true;
      }
      return false;
    } catch (e) {
      debugPrint('Error retrying quiz for step $stepIndex: $e');
      state = state.copyWith(error: 'Quiz generation failed. Please try again.');
      return false;
    }
  }

  /// Check if the quiz for a given step has been completed.
  bool isQuizCompletedForStep(int stepIndex) {
    final session = state.session;
    if (session == null) return true; // No session = no gating
    if (stepIndex < 0 || stepIndex >= session.steps.length) return true;
    final step = session.steps[stepIndex];
    // No quiz means no gating
    if (step.quiz == null || step.quiz!.isEmpty) return true;
    // Quiz is completed if score or non-empty answers exist
    return step.quizScore != null ||
        (step.userAnswers != null &&
            step.userAnswers!.isNotEmpty &&
            step.userAnswers!.values.any(
                (v) => v != null && v.toString().trim().isNotEmpty));
  }

  void sendFollowUpChat(String content) {
    final session = state.session;
    if (session != null && !_wsService.isConnected) {
      debugPrint('Reconnecting WebSocket for session ${session.sessionId}...');
      _wsService.connect(session.sessionId);
    }
    _wsService.sendChat(content);
  }

  Future<void> loadSession(String sessionId, {bool fromStepComplete = false, bool silent = false}) async {
    _apiFetchStopwatch.reset();
    _apiFetchStopwatch.start();

    if (!silent) {
      final isSwitchingSession = state.session != null && state.session!.sessionId != sessionId;
      state = state.copyWith(
        clearSession: isSwitchingSession,
        activeStepIndex: isSwitchingSession ? 0 : state.activeStepIndex,
        isLoading: true,
        isSynthesizing: fromStepComplete,
        clearError: true,
      );
    }
    try {
      var response = await _service.fetchSessionById(sessionId);
      _apiFetchStopwatch.stop();
      _lastApiFetchMs = _apiFetchStopwatch.elapsedMilliseconds;
      
      int stepIndex = response.currentStepIndex;
      // Safety check: ensure index is within bounds (stay on final milestone upon completion)
      if (response.steps.isNotEmpty && stepIndex >= response.steps.length) {
        stepIndex = response.steps.length - 1;
      }

      // Preserve quiz results, videos, and papers from local state when the server response has
      // empty fields (prevents wiping submitted answers or real-time media on session reload).
      // Crucial: Only merge if existingSession is for the EXACT SAME session ID to prevent cross-topic leaks.
      final existingSession = state.session;
      if (existingSession != null &&
          existingSession.sessionId == response.sessionId &&
          existingSession.steps.isNotEmpty) {
        for (int i = 0; i < response.steps.length && i < existingSession.steps.length; i++) {
          final localStep = existingSession.steps[i];
          final serverStep = response.steps[i];

          final bool localHasQuiz = localStep.quizScore != null ||
              (localStep.userAnswers != null && localStep.userAnswers!.isNotEmpty);
          final bool serverLacksQuiz = serverStep.quizScore == null ||
              serverStep.userAnswers == null ||
              serverStep.userAnswers!.isEmpty;

          final bool localHasQuizQuestions = localStep.quiz != null && localStep.quiz!.isNotEmpty;
          final bool serverLacksQuizQuestions = serverStep.quiz == null || serverStep.quiz!.isEmpty;

          final bool localHasVideos = localStep.videos != null && localStep.videos!.isNotEmpty;
          final bool serverLacksVideos = serverStep.videos == null || serverStep.videos!.isEmpty;

          final bool localHasPapers = localStep.papers != null && localStep.papers!.isNotEmpty;
          final bool serverLacksPapers = serverStep.papers == null || serverStep.papers!.isEmpty;

          if ((localHasQuiz && serverLacksQuiz) || 
              (localHasQuizQuestions && serverLacksQuizQuestions) ||
              (localHasVideos && serverLacksVideos) || 
              (localHasPapers && serverLacksPapers)) {
            response = response.copyWith(
              steps: List.from(response.steps)
                ..[i] = serverStep.copyWith(
                  quiz: (serverStep.quiz != null && serverStep.quiz!.isNotEmpty)
                      ? serverStep.quiz
                      : localStep.quiz,
                  quizScore: serverStep.quizScore ?? localStep.quizScore,
                  userAnswers: (serverStep.userAnswers != null && serverStep.userAnswers!.isNotEmpty)
                      ? serverStep.userAnswers
                      : localStep.userAnswers,
                  userFullAnswers: (serverStep.userFullAnswers != null && serverStep.userFullAnswers!.isNotEmpty)
                      ? serverStep.userFullAnswers
                      : (localStep.userFullAnswers ?? localStep.userAnswers),
                  videos: (serverStep.videos != null && serverStep.videos!.isNotEmpty)
                      ? serverStep.videos
                      : localStep.videos,
                  papers: (serverStep.papers != null && serverStep.papers!.isNotEmpty)
                      ? serverStep.papers
                      : localStep.papers,
                ),
            );
          }
        }
      }

      // When loading after step_complete or silent sync, preserve the user's current view
      // position instead of jumping to the server's currentStepIndex, only if for the same session.
      if ((fromStepComplete || silent) &&
          existingSession != null &&
          existingSession.sessionId == response.sessionId) {
        stepIndex = state.activeStepIndex;
        // Ensure the index is still valid with the new response
        if (stepIndex >= response.steps.length) {
          stepIndex = response.steps.isNotEmpty ? response.steps.length - 1 : 0;
        }
      }

      debugPrint('📥 [Client API] Session payload retrieved in ${_lastApiFetchMs}ms (silent: $silent). Initiating UI render for Step $stepIndex...');

      _uiRenderStopwatch.reset();
      _uiRenderStopwatch.start();

      final targetStepIndex = stepIndex;
      final wasStepGeneration = _isStepGenerationActive || fromStepComplete;

      state = state.copyWith(
        session: response,
        activeStepIndex: stepIndex,
        isLoading: false,
        isSynthesizing: false,
      );

      // Measure time until the frame is laid out and painted on screen
      WidgetsBinding.instance.addPostFrameCallback((_) {
        _uiRenderStopwatch.stop();
        final renderMs = _uiRenderStopwatch.elapsedMilliseconds;

        if (wasStepGeneration && _stepTotalStopwatch.isRunning) {
          _stepTotalStopwatch.stop();
          final totalMs = _stepTotalStopwatch.elapsedMilliseconds;
          debugPrint('''
╔════════════════════════════════════════════════════════════════════
║ 🎨 [Client UI Render Performance] Step $targetStepIndex
╟────────────────────────────────────────────────────────────────────
║  • Backend Agents Pipeline (WS):   ${_lastBackendMs.toString().padLeft(6)} ms (${(_lastBackendMs / 1000).toStringAsFixed(2)}s)
║  • Session Data Fetch (HTTP API):   ${_lastApiFetchMs.toString().padLeft(6)} ms (${(_lastApiFetchMs / 1000).toStringAsFixed(2)}s)
║  • Flutter UI Build & Frame Paint:  ${renderMs.toString().padLeft(6)} ms (${(renderMs / 1000).toStringAsFixed(2)}s)
╟────────────────────────────────────────────────────────────────────
║  ⚡ TOTAL TIME TO RENDER STEP UI:    ${totalMs.toString().padLeft(6)} ms (${(totalMs / 1000).toStringAsFixed(2)}s)
╚════════════════════════════════════════════════════════════════════''');
          _isStepGenerationActive = false;
        } else {
          debugPrint('''
╔════════════════════════════════════════════════════════════════════
║ 🎨 [Client UI Render Performance] Session Loaded
╟────────────────────────────────────────────────────────────────────
║  • Session Data Fetch (HTTP API):   ${_lastApiFetchMs.toString().padLeft(6)} ms
║  • Flutter UI Build & Frame Paint:  ${renderMs.toString().padLeft(6)} ms
╟────────────────────────────────────────────────────────────────────
║  ⚡ TOTAL TIME TO RENDER UI:         ${(_lastApiFetchMs + renderMs).toString().padLeft(6)} ms
╚════════════════════════════════════════════════════════════════════''');
        }
      });
      
      // Only connect to WebSocket if it's a new session load, to avoid double "plan" events
      // when refreshing the session data after step_complete or silent sync.
      if (!fromStepComplete && !silent) {
        _wsService.connect(sessionId);
      }
    } catch (e) {
      _uiRenderStopwatch.stop();
      _stepTotalStopwatch.stop();
      _isStepGenerationActive = false;
      if (!silent) {
        state = state.copyWith(isLoading: false, isSynthesizing: false, error: e.toString());
      }
    }
  }

  void setActiveStep(int index) {
    if (state.session != null && index >= 0 && index < state.session!.steps.length) {
      final step = state.session!.steps[index];
      if (step.tutorExplanation == null) {
        debugPrint('🚀 [Client] Switching to ungenerated Step $index. Requesting backend generation...');
        _currentTrackingStepIndex = index;
        _stepTotalStopwatch.reset();
        _stepTotalStopwatch.start();
        _backendStopwatch.reset();
        _backendStopwatch.start();
        _isStepGenerationActive = true;

        state = state.copyWith(activeStepIndex: index, isLoading: true, isSynthesizing: true);
        _wsService.sendStartStep(index);
      } else {
        debugPrint('🔄 [Client] Switching to cached Step $index...');
        _uiRenderStopwatch.reset();
        _uiRenderStopwatch.start();

        state = state.copyWith(activeStepIndex: index);

        WidgetsBinding.instance.addPostFrameCallback((_) {
          _uiRenderStopwatch.stop();
          debugPrint('🎨 [Client UI] Step $index UI rendered to screen in ${_uiRenderStopwatch.elapsedMilliseconds}ms (frame layout & paint)');
        });
      }
    }
  }

  void clearSession() {
    _wsService.disconnect();
    state = state.copyWith(
      clearSession: true,
      activeStepIndex: 0,
      isLoading: false,
      isSynthesizing: false,
    );
  }
}

final activeSessionProvider = NotifierProvider<ActiveSessionNotifier, ActiveSessionState>(() {
  return ActiveSessionNotifier();
});
