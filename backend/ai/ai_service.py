"""
StudyMate AI - AI Orchestration Service
Supports Google Gemini, Anthropic Claude, Groq, OpenAI, DeepSeek, Ollama, and humanized academic post-processing.
"""
import os
import json
from typing import Optional, Dict, Any
from config import Config
from ai.prompt_manager import build_assignment_prompt, build_quiz_prompt
from ai.answer_generator import generate_local_fallback
from ai.answer_validator import validate_answer
from ai.humanizer import humanize_academic_text
from ai.providers import get_provider
from ai.providers.factory import resolve_provider_key
from utils.logger import get_logger

logger = get_logger('studymate.ai.service')

def generate_answer_for_task(
    task_dict: Dict[str, Any],
    provider_name: Optional[str] = None,
    model_name: Optional[str] = None,
    api_key: Optional[str] = None
) -> str:
    """
    Main entry point for generating assignment and quiz answers across configured or requested AI providers.
    Applies humanized academic writing constraints and post-processing to eliminate AI formatting artifacts.
    """
    task_type = task_dict.get('type', 'ASSIGNMENT')
    title = task_dict.get('title', 'Academic Task')
    description = task_dict.get('description', '')
    custom_prompt = task_dict.get('custom_prompt')

    if task_type == 'QUIZ':
        prompt = build_quiz_prompt(title, description, custom_prompt)
        system_prompt = (
            "You are StudyMate AI, an expert academic tutor specialized in accurately solving and explaining "
            "university quiz questions with clarity, precision, and authentic human language. You format solutions "
            "cleanly without AI artifacts like markdown tables, horizontal rules, or em-dashes."
        )
    else:
        prompt = build_assignment_prompt(title, description, custom_prompt)
        system_prompt = (
            "You are StudyMate AI, an articulate undergraduate university student writing authentic, humanized "
            "coursework solutions. You compose thoughtful, continuous prose without AI formatting tropes such as "
            "horizontal divider rules, markdown tables, em-dashes, or excessive bullet points."
        )

    selected_provider_name = (provider_name or Config.AI_PROVIDER or "google").strip().lower()

    if selected_provider_name == "fallback":
        logger.info("[StudyMate AI] Generating solution via offline template fallback...")
        raw_answer = generate_local_fallback(task_dict)
    else:
        try:
            provider = get_provider(
                provider_name=selected_provider_name,
                api_key=api_key,
                model_name=model_name
            )

            if provider.is_configured():
                logger.info(f"[StudyMate AI] Calling {provider.display_name} (Model: {provider.model_name}) for task '{title}'...")
                raw_answer = provider.generate_response(prompt, system_prompt=system_prompt)
            else:
                logger.warning(f"[StudyMate AI] Provider '{selected_provider_name}' has no API key configured. Using offline fallback.")
                raw_answer = generate_local_fallback(task_dict)

        except Exception as e:
            logger.error(f"[StudyMate AI] Error calling {selected_provider_name} API: {e}")
            # If a client-provided API key failed, retry using the server's .env key if available
            server_key = resolve_provider_key(selected_provider_name)
            retried_success = False
            if api_key and server_key and api_key != server_key:
                try:
                    logger.info(f"[StudyMate AI] Retrying {selected_provider_name} with server .env API key...")
                    retry_provider = get_provider(
                        provider_name=selected_provider_name,
                        api_key=server_key,
                        model_name=model_name
                    )
                    if retry_provider.is_configured():
                        raw_answer = retry_provider.generate_response(prompt, system_prompt=system_prompt)
                        retried_success = True
                except Exception as retry_err:
                    logger.error(f"[StudyMate AI] Server key retry also failed: {retry_err}")

            if not retried_success:
                if Config.AI_FALLBACK_ON_ERROR:
                    logger.info("[StudyMate AI] Falling back to intelligent local template generator...")
                    raw_answer = generate_local_fallback(task_dict)
                else:
                    raise e

    # Apply academic humanizer post-processor
    answer = humanize_academic_text(raw_answer)

    # Validate output
    val = validate_answer(answer, task_dict)
    logger.info(f"[StudyMate AI] Generation result validation: {val}")

    return answer

def generate_study_material(
    action: str,
    topic: str,
    provider_name: Optional[str] = None,
    model_name: Optional[str] = None,
    api_key: Optional[str] = None
) -> str:
    """
    Generate explanations, summaries, notes, or practice questions using configured or requested AI providers.
    """
    prompt = (
        f"StudyMate AI acting as an academic tutor. Please {action} the following topic for a university student:\n\n"
        f"Topic: {topic}\n\n"
        f"Please provide a clear, comprehensive, and well-structured response with clean headings and continuous prose. "
        f"Do not use markdown tables, horizontal divider rules, or em-dashes."
    )
    system_prompt = "You are StudyMate AI, an expert academic tutor dedicated to high quality, humanized coursework explanations, notes, and study guides."

    selected_provider_name = (provider_name or Config.AI_PROVIDER or "google").strip().lower()

    if selected_provider_name == "fallback":
        return humanize_academic_text(generate_local_fallback({}, action=action, topic=topic))

    try:
        provider = get_provider(
            provider_name=selected_provider_name,
            api_key=api_key,
            model_name=model_name
        )

        if provider.is_configured():
            logger.info(f"[StudyMate AI] Generating study material via {provider.display_name} ({provider.model_name}) for '{topic}'...")
            raw = provider.generate_response(prompt, system_prompt=system_prompt)
            return humanize_academic_text(raw)
        else:
            logger.warning(f"[StudyMate AI] Provider '{selected_provider_name}' has no API key configured. Using local study generator.")
            return humanize_academic_text(generate_local_fallback({}, action=action, topic=topic))

    except Exception as e:
        logger.error(f"[StudyMate AI] Error generating study material via {selected_provider_name}: {e}")
        if Config.AI_FALLBACK_ON_ERROR:
            logger.info("[StudyMate AI] Falling back to local study material template...")
            return humanize_academic_text(generate_local_fallback({}, action=action, topic=topic))
        else:
            raise e
