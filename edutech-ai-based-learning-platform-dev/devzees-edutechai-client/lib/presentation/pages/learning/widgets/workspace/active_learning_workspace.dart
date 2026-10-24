import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../../../../core/providers/active_session_provider.dart';
import '../../../../../core/theme/app_colors.dart';
import '../../../../../core/theme/text_styles.dart';
import 'unified_learning_command_hub.dart';
import 'split_learning_workspace.dart';

class ActiveLearningWorkspace extends ConsumerWidget {
  const ActiveLearningWorkspace({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final activeState = ref.watch(activeSessionProvider);
    final session = activeState.session;

    if (session == null) {
      return const SizedBox.shrink();
    }

    final int maxUnlockedIndex = (session.currentStepIndex > session.stepsCompleted
            ? session.currentStepIndex
            : session.stepsCompleted)
        .clamp(0, session.steps.isNotEmpty ? session.steps.length - 1 : 0);

    final isMobile = MediaQuery.of(context).size.width < 800;

    return NestedScrollView(
      headerSliverBuilder: (context, innerBoxIsScrolled) {
        return [
          SliverToBoxAdapter(
            child: Padding(
              padding: isMobile
                  ? const EdgeInsets.fromLTRB(12.0, 10.0, 12.0, 6.0)
                  : const EdgeInsets.fromLTRB(20.0, 16.0, 20.0, 10.0),
              child: UnifiedLearningCommandHub(
                session: session,
                activeIndex: activeState.activeStepIndex,
                maxUnlockedIndex: maxUnlockedIndex,
                onStepTapped: (index) {
                  ref.read(activeSessionProvider.notifier).setActiveStep(index);
                },
              ),
            ),
          ),
        ];
      },
      // Main Content Area — Now uses the dual-panel split workspace
      body: _StepContentContainer(
        activeState: activeState,
        session: session,
      ),
    );
  }
}

class _StepContentContainer extends ConsumerStatefulWidget {
  final ActiveSessionState activeState;
  final dynamic session;

  const _StepContentContainer({
    required this.activeState,
    required this.session,
  });

  @override
  ConsumerState<_StepContentContainer> createState() => _StepContentContainerState();
}

class _StepContentContainerState extends ConsumerState<_StepContentContainer> {
  bool _isAdvancing = false;
  bool _isRetrying = false;

  @override
  Widget build(BuildContext context) {
    final currentIndex = widget.activeState.activeStepIndex;
    final totalSteps = widget.session.steps.length;
    final maxUnlockedIndex = (widget.session.currentStepIndex > widget.session.stepsCompleted
            ? widget.session.currentStepIndex
            : widget.session.stepsCompleted)
        .clamp(0, totalSteps > 0 ? totalSteps - 1 : 0);

    final currentStep = widget.session.steps[currentIndex];

    // Check quiz gating: disable forward navigation if quiz is pending
    final hasQuiz = currentStep.quiz != null && currentStep.quiz!.isNotEmpty;
    final isQuizDone = currentStep.quizScore != null ||
        (currentStep.userAnswers != null &&
            currentStep.userAnswers!.isNotEmpty &&
            currentStep.userAnswers!.values.any(
                (v) => v != null && v.toString().trim().isNotEmpty));
    final isQuizGated = hasQuiz && !isQuizDone;

    final isStepComplete = currentStep.status == 'complete' ||
        currentIndex < widget.session.stepsCompleted;
    final isGenerating = widget.activeState.isLoading || widget.activeState.isSynthesizing;
    final isQuizMissingOrFailed = !hasQuiz && !isGenerating && !isStepComplete;
    final isLastStep = currentIndex >= totalSteps - 1;

    final isMobile = MediaQuery.of(context).size.width < 800;

    return Container(
      width: double.infinity,
      margin: isMobile
          ? const EdgeInsets.fromLTRB(10, 0, 10, 6)
          : const EdgeInsets.fromLTRB(24, 0, 24, 24),
      clipBehavior: Clip.hardEdge,
      decoration: BoxDecoration(
        gradient: AppColors.commandHubGradient,
        borderRadius: BorderRadius.circular(18),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.35),
            blurRadius: 30,
            offset: const Offset(0, 10),
          ),
          BoxShadow(
            color: AppColors.purple.withValues(alpha: 0.08),
            blurRadius: 20,
            spreadRadius: 0,
          ),
        ],
      ),
      child: Column(
        children: [
          if (isQuizMissingOrFailed)
            _QuizFallbackBanner(
              isMobile: isMobile,
              isLastStep: isLastStep,
              isAdvancing: _isAdvancing,
              isRetrying: _isRetrying,
              onRetry: () async {
                if (_isRetrying || _isAdvancing) return;
                setState(() => _isRetrying = true);
                try {
                  await ref
                      .read(activeSessionProvider.notifier)
                      .retryQuizForStep(currentIndex);
                } finally {
                  if (mounted) setState(() => _isRetrying = false);
                }
              },
              onSkipAndContinue: () async {
                if (_isAdvancing || _isRetrying) return;
                setState(() => _isAdvancing = true);
                try {
                  await ref
                      .read(activeSessionProvider.notifier)
                      .completeAndAdvanceStep(currentIndex);
                } finally {
                  if (mounted) setState(() => _isAdvancing = false);
                }
              },
            ),
          Expanded(
            child: widget.activeState.isLoading
                ? const Padding(
                    padding: EdgeInsets.all(48),
                    child: Center(child: CircularProgressIndicator()),
                  )
                : widget.session.steps.isNotEmpty
                    ? SplitLearningWorkspace(
                        key: ValueKey('split_step_${widget.session.sessionId}_$currentIndex'),
                        session: widget.session,
                        activeState: widget.activeState,
                        currentStepIndex: currentIndex,
                        totalSteps: totalSteps,
                        maxUnlockedIndex: maxUnlockedIndex,
                        isQuizGated: isQuizGated,
                        onStepChange: (index) {
                          ref.read(activeSessionProvider.notifier).setActiveStep(index);
                        },
                      )
                    : Center(
                        child: Text(
                          'No steps available.',
                          style: AppTextStyles.bodyPrimary.copyWith(color: AppColors.textMuted),
                        ),
                      ),
          ),
        ],
      ),
    );
  }
}

class _QuizFallbackBanner extends StatelessWidget {
  final bool isMobile;
  final bool isLastStep;
  final bool isAdvancing;
  final bool isRetrying;
  final VoidCallback onRetry;
  final VoidCallback onSkipAndContinue;

  const _QuizFallbackBanner({
    required this.isMobile,
    required this.isLastStep,
    required this.isAdvancing,
    required this.isRetrying,
    required this.onRetry,
    required this.onSkipAndContinue,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: EdgeInsets.symmetric(
        horizontal: isMobile ? 14 : 20,
        vertical: isMobile ? 10 : 12,
      ),
      decoration: BoxDecoration(
        color: AppColors.surfaceMid.withValues(alpha: 0.95),
        border: Border(
          bottom: BorderSide(
            color: AppColors.accentAmber.withValues(alpha: 0.4),
            width: 1.2,
          ),
        ),
      ),
      child: isMobile
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    Container(
                      padding: const EdgeInsets.all(5),
                      decoration: BoxDecoration(
                        color: AppColors.accentAmber.withValues(alpha: 0.18),
                        borderRadius: BorderRadius.circular(6),
                      ),
                      child: const Icon(
                        Icons.quiz_outlined,
                        size: 15,
                        color: AppColors.accentAmber,
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        'Knowledge Check Quiz Unavailable',
                        style: AppTextStyles.captionBold.copyWith(
                          color: AppColors.accentAmber,
                          fontSize: 12,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                Text(
                  'Quiz generation was interrupted. You may retry or safely continue.',
                  style: AppTextStyles.caption.copyWith(
                    color: AppColors.textMuted,
                    fontSize: 11,
                  ),
                ),
                const SizedBox(height: 10),
                Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: [
                    _buildRetryButton(),
                    const SizedBox(width: 8),
                    _buildSkipButton(),
                  ],
                ),
              ],
            )
          : Row(
              children: [
                Container(
                  padding: const EdgeInsets.all(7),
                  decoration: BoxDecoration(
                    color: AppColors.accentAmber.withValues(alpha: 0.18),
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(
                      color: AppColors.accentAmber.withValues(alpha: 0.35),
                      width: 1,
                    ),
                  ),
                  child: const Icon(
                    Icons.quiz_outlined,
                    size: 18,
                    color: AppColors.accentAmber,
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Row(
                        children: [
                          Text(
                            'Knowledge Check Quiz Unavailable',
                            style: AppTextStyles.captionBold.copyWith(
                              color: Colors.white,
                              fontSize: 12.5,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const SizedBox(width: 8),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1.5),
                            decoration: BoxDecoration(
                              color: AppColors.accentAmber.withValues(alpha: 0.2),
                              borderRadius: BorderRadius.circular(4),
                            ),
                            child: Text(
                              'Fallback',
                              style: AppTextStyles.badge.copyWith(
                                color: AppColors.accentAmber,
                                fontSize: 9,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 2),
                      Text(
                        'Quiz was not generated for this step. You can retry generating it or safely continue your journey.',
                        style: AppTextStyles.caption.copyWith(
                          color: AppColors.textMuted,
                          fontSize: 11.5,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 16),
                _buildRetryButton(),
                const SizedBox(width: 10),
                _buildSkipButton(),
              ],
            ),
    );
  }

  Widget _buildRetryButton() {
    return MouseRegion(
      cursor: isRetrying || isAdvancing ? SystemMouseCursors.basic : SystemMouseCursors.click,
      child: GestureDetector(
        onTap: isRetrying || isAdvancing ? null : onRetry,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
          decoration: BoxDecoration(
            color: Colors.white.withValues(alpha: 0.06),
            borderRadius: BorderRadius.circular(8),
            border: Border.all(
              color: AppColors.glassBorder,
              width: 1,
            ),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (isRetrying)
                const SizedBox(
                  width: 12,
                  height: 12,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    valueColor: AlwaysStoppedAnimation<Color>(AppColors.accentAmber),
                  ),
                )
              else
                const Icon(
                  Icons.refresh_rounded,
                  size: 13,
                  color: AppColors.accentAmber,
                ),
              const SizedBox(width: 6),
              Text(
                'Retry Quiz',
                style: AppTextStyles.badge.copyWith(
                  color: isRetrying ? AppColors.textMuted : AppColors.accentAmber,
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildSkipButton() {
    return MouseRegion(
      cursor: isAdvancing || isRetrying ? SystemMouseCursors.basic : SystemMouseCursors.click,
      child: GestureDetector(
        onTap: isAdvancing || isRetrying ? null : onSkipAndContinue,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
          decoration: BoxDecoration(
            gradient: isLastStep ? AppColors.amberGradient : AppColors.primaryGradient,
            borderRadius: BorderRadius.circular(8),
            boxShadow: [
              BoxShadow(
                color: (isLastStep ? AppColors.accentAmber : AppColors.primary).withValues(alpha: 0.35),
                blurRadius: 8,
                offset: const Offset(0, 2),
              ),
            ],
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (isAdvancing)
                const SizedBox(
                  width: 12,
                  height: 12,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    valueColor: AlwaysStoppedAnimation<Color>(Colors.white),
                  ),
                )
              else
                Icon(
                  isLastStep ? Icons.emoji_events_rounded : Icons.arrow_forward_rounded,
                  size: 13,
                  color: Colors.white,
                ),
              const SizedBox(width: 6),
              Text(
                isLastStep ? 'Complete Journey' : 'Skip Quiz & Continue',
                style: AppTextStyles.badge.copyWith(
                  color: Colors.white,
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
