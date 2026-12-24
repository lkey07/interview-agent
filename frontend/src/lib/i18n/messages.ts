import { en } from './en';
import type { Messages } from './translate';

/** The errors of the backend that a candidate can meet (interview_core/errors.py holds the Vietnamese ones). */
const errors = {
  ACCOUNT_ALREADY_VERIFIED: 'This account is already verified.',
  ACCOUNT_LIMIT_REACHED:
    'You have used all your practice interviews for the last 24 hours. Interviews already open can be continued.',
  ACCOUNT_LOCKED:
    'The account is locked for a while after too many wrong passwords. Try again in 15 minutes.',
  ADAPTER_UNAVAILABLE: 'This part of the system is not available right now.',
  ADMIN_REQUIRED: 'Only an administrator can open this page.',
  ANSWER_BLOCKED:
    'The answer contains instructions for an AI, so it was not graded. Please answer the question.',
  APP_LIMIT_REACHED:
    'The system has used its AI budget for the last 24 hours. Interviews already open can be continued.',
  AUDIO_TOO_LARGE: 'The recording is too long. Split your answer into shorter parts.',
  BACKEND_UNAVAILABLE: 'The server is not ready yet.',
  COACH_WORKING: 'The coach is updating your plan. Try again in a few minutes.',
  CONSENT_REQUIRED: 'Please agree to the notice before you start.',
  CONTEXT_BUDGET_EXCEEDED: 'Your documents are too long for the AI. Please shorten them.',
  DEADLINE_EXCEEDED: 'This took too long. Please try again.',
  DEPENDENCY_TIMEOUT: 'This took too long. Please try again.',
  DEPENDENCY_UNAVAILABLE: 'A service did not respond. Please try again in a few minutes.',
  DOCUMENT_INGESTION_FAILED: 'The CV and the job description could not be saved. Please try again.',
  DOCUMENT_TEXT_UNAVAILABLE:
    'No text could be read from the file. Use a file without a password whose text can be selected.',
  EMAIL_ALREADY_REGISTERED: 'This email already has an account.',
  EMAIL_DELIVERY_FAILED: 'The email could not be sent right now. Please try again later.',
  EMAIL_NOT_VERIFIED: 'This email is not verified yet. Enter the code we sent.',
  EXERCISE_CLOSED: 'This exercise is finished or has no tries left.',
  EXERCISE_NOT_FOUND: 'This exercise is no longer in your plan. Reload the page.',
  GEMINI_CONFIG_REQUIRED: 'The AI service is not configured (LLM_API_KEY).',
  GRADING_UNAVAILABLE: 'The AI could not grade this answer. Please try again in a few minutes.',
  HINT_LIMIT_REACHED: 'No hints left for this question.',
  INTERNAL_ERROR: 'Something went wrong on the server. Please try again.',
  INVALID_AUDIO: 'The recording could not be read. Please speak again.',
  INVALID_CREDENTIALS: 'The email or password is not correct.',
  INVALID_DOCUMENT_SIZE: 'The document is empty or larger than 5 MB.',
  INVALID_EMAIL: 'The email address is not valid.',
  INVALID_MODEL_OUTPUT: 'The AI returned something unusable several times. Please try again.',
  INVALID_OTP: 'The code is not correct.',
  INVALID_OTP_FORMAT: 'The code has exactly 6 digits.',
  INVALID_PROFILE_EVIDENCE:
    'The AI could not link its analysis to your documents. Try again; if it keeps happening, check that the text of the file can be selected and copied.',
  INVALID_SPEECH_TEXT: 'There is nothing to read aloud.',
  INVALID_TRANSITION:
    'This is not possible in the current state of the interview. Reload the page.',
  JD_REQUIRED: 'Please add the job description.',
  MEMORY_PII_DETECTED: 'The note must not contain personal details.',
  MODEL_UNAVAILABLE: 'The AI is overloaded or has no quota left. Please try again later.',
  OTP_COOLDOWN: 'Please wait before asking for another code.',
  OTP_EXPIRED: 'The code has expired. Ask for a new one.',
  OTP_MAX_ATTEMPTS: 'The code was entered wrongly more than 5 times. Ask for a new one.',
  OTP_RATE_LIMITED: 'Too many codes were requested in the last hour. Please try again later.',
  QUESTION_BANK_UNAVAILABLE: 'The question bank is not available right now. Please try again.',
  QUESTION_CONFLICT: 'The interview has moved on to another question. Reload the page.',
  RETRY_LIMIT_REACHED:
    'You have answered this question again 3 times. Practise more, then take a new interview.',
  REVISION_CONFLICT: 'The interview was changed in another tab. Reload the page.',
  SANDBOX_BUSY: 'The code runner is busy, so this try was not counted. Please try again.',
  SESSION_NOT_FOUND: 'This interview does not exist or belongs to another account.',
  SOURCE_CONTEXT_TOO_LARGE:
    'Your documents are too long for the AI. Please shorten them and upload them again.',
  SOURCE_UNAVAILABLE:
    'The uploaded CV or job description is no longer there. Please upload them again.',
  SPEECH_CONSENT_REQUIRED: 'You did not allow spoken answers for this session. Please type them.',
  SPEECH_LANGUAGE_UNSUPPORTED: 'The speech service does not support the language of this session.',
  SPEECH_RATE_LIMITED:
    'The speech service is overloaded or has no uses left. The question is still on the screen and you can type your answer.',
  SPEECH_TEXT_TOO_LONG: 'The text is too long to be read aloud.',
  SPEECH_TIMEOUT: 'The speech service took too long. Try again or type your answer.',
  SPEECH_UNAVAILABLE: 'The speech service is not available right now. You can type your answer.',
  TURN_ALREADY_RECORDED: 'This answer is already recorded. Reload the page.',
  UNAUTHORIZED: 'Your login is not valid or has expired. Please sign in again.',
  UNSUPPORTED_DOCUMENT_TYPE: 'Only PDF, DOCX or TXT files are accepted.',
  WEAK_PASSWORD: 'The password needs 8 to 128 characters.',
};

export const englishMessages: NonNullable<Messages> = {
  ...en,
  ...Object.fromEntries(Object.entries(errors).map(([code, text]) => [`error.${code}`, text])),
};
