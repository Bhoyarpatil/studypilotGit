import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:devzees_edutechai_client/data/models/learning/session_model.dart';
import 'package:devzees_edutechai_client/data/models/learning/session_response.dart';
import 'package:devzees_edutechai_client/data/models/learning/milestone_step.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/main_content/recent_journey_card.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/sidebar/learning_history_item.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/workspace/unified_learning_command_hub.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/workspace/knowledge_check_quiz.dart';

import 'package:devzees_edutechai_client/core/providers/active_session_provider.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/workspace/split_learning_workspace.dart';

void main() {
  group('Responsive Layout Overflow Regression Tests', () {
    final testSessionModel = SessionModel(
      sessionId: 'sess_test_1',
      topic: 'Variable Frequency Drives & Motor Inverters with Very Long Subtitle',
      learningMode: 'Socratic Tutor',
      studentLevel: 'Intermediate',
      isComplete: false,
      stepsCompleted: 2,
      totalSteps: 5,
      xpEarned: 240,
      createdAt: DateTime.now(),
    );

    final testSessionResponse = SessionResponse(
      sessionId: 'sess_test_2',
      topic: 'Variable Frequency Drives & Inverter PWM Control with Feedback',
      learningMode: 'Socratic Tutor',
      studentLevel: 'Intermediate',
      createdAt: DateTime.now(),
      currentStepIndex: 1,
      xpEarned: 450,
      stepsCompleted: 2,
      steps: [
        MilestoneStep(
          index: 0,
          title: 'Introduction to VFDs and Principles',
          description: 'Basic introduction to VFD circuitry',
          status: 'complete',
          quiz: const [],
        ),
        MilestoneStep(
          index: 1,
          title: 'Inverter PWM Modulation and Switching',
          description: 'PWM carrier generation and control',
          status: 'in_progress',
          quiz: [
            {
              'question': 'What component converts DC bus voltage into AC frequency in a VFD?',
              'options': ['Inverter (PWM)', 'Rectifier', 'Capacitor Bank', 'Tachometer'],
              'answer_index': 0,
              'explanation': 'The PWM inverter bridges the DC bus to synthesize variable frequency AC.',
            },
          ],
        ),
      ],
    );

    testWidgets('RecentJourneyCard does not overflow at narrow widths (240px to 360px)', (tester) async {
      for (final width in [240.0, 280.0, 320.0, 360.0]) {
        tester.view.physicalSize = Size(width, 600);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          ProviderScope(
            child: MaterialApp(
              home: Scaffold(
                body: SizedBox(
                  width: width,
                  child: RecentJourneyCard(
                    session: testSessionModel,
                    onContinue: () {},
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(tester.takeException(), isNull, reason: 'Overflow occurred at width $width');
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    testWidgets('LearningHistoryItem does not overflow in constrained sidebar (200px to 280px)', (tester) async {
      for (final width in [200.0, 240.0, 280.0]) {
        tester.view.physicalSize = Size(width, 400);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          ProviderScope(
            child: MaterialApp(
              home: Scaffold(
                body: SizedBox(
                  width: width,
                  child: LearningHistoryItem(
                    session: testSessionModel,
                    index: 0,
                    expanded: true,
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(tester.takeException(), isNull, reason: 'Overflow in LearningHistoryItem at width $width');
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    testWidgets('UnifiedLearningCommandHub does not overflow at critical breakpoint (1050px) or responsive widths', (tester) async {
      // 1050px was the exact desktop width where RenderFlex overflowed by ~48px before the fix!
      for (final width in [1400.0, 1180.0, 1050.0, 800.0, 400.0]) {
        tester.view.physicalSize = Size(width, 900);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          ProviderScope(
            child: MaterialApp(
              home: Scaffold(
                body: SingleChildScrollView(
                  child: SizedBox(
                    width: width,
                    child: UnifiedLearningCommandHub(
                      session: testSessionResponse,
                      activeIndex: 1,
                      maxUnlockedIndex: 1,
                      onStepTapped: (_) {},
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(tester.takeException(), isNull, reason: 'Overflow in UnifiedLearningCommandHub at width $width');
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    testWidgets('KnowledgeCheckQuiz renders without horizontal overflow across split workspace widths', (tester) async {
      for (final width in [320.0, 360.0, 420.0, 600.0]) {
        tester.view.physicalSize = Size(width, 800);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          ProviderScope(
            child: MaterialApp(
              home: Scaffold(
                body: SingleChildScrollView(
                  child: SizedBox(
                    width: width,
                    child: KnowledgeCheckQuiz(
                      stepIndex: 1,
                      step: testSessionResponse.steps[1],
                      quiz: testSessionResponse.steps[1].quiz,
                      onNextStep: () async {},
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(tester.takeException(), isNull, reason: 'Overflow in KnowledgeCheckQuiz at width $width');
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    testWidgets('KnowledgeCheckQuiz submitted state renders feedback, score, and review controls without overflow', (tester) async {
      final submittedStep = testSessionResponse.steps[1].copyWith(
        quizScore: 100.0,
        userAnswers: {'0': 0},
      );
      for (final width in [280.0, 320.0, 360.0, 420.0, 600.0]) {
        tester.view.physicalSize = Size(width, 900);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          ProviderScope(
            child: MaterialApp(
              home: Scaffold(
                body: SingleChildScrollView(
                  child: SizedBox(
                    width: width,
                    child: KnowledgeCheckQuiz(
                      stepIndex: 1,
                      step: submittedStep,
                      quiz: submittedStep.quiz,
                      onNextStep: () async {},
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(tester.takeException(), isNull, reason: 'Overflow in submitted KnowledgeCheckQuiz at width $width');
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    testWidgets('SplitLearningWorkspace renders desktop side-by-side and mobile layouts without overflow', (tester) async {
      final activeState = ActiveSessionState(
        session: testSessionResponse,
        activeStepIndex: 1,
        isLoading: false,
      );

      for (final width in [1280.0, 1050.0, 850.0, 600.0, 360.0]) {
        tester.view.physicalSize = Size(width, 800);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          ProviderScope(
            child: MaterialApp(
              home: Scaffold(
                body: SizedBox(
                  width: width,
                  height: 800,
                  child: SplitLearningWorkspace(
                    session: testSessionResponse,
                    activeState: activeState,
                    currentStepIndex: 1,
                    totalSteps: 2,
                    maxUnlockedIndex: 1,
                    isQuizGated: false,
                    onStepChange: (_) {},
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pump();

        expect(tester.takeException(), isNull, reason: 'Overflow in SplitLearningWorkspace at width $width');
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });
  });
}
