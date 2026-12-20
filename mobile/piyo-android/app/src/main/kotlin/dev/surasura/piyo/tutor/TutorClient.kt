package dev.surasura.piyo.tutor

import com.anthropic.client.AnthropicClient
import com.anthropic.client.okhttp.AnthropicOkHttpClient
import com.anthropic.core.JsonValue
import com.anthropic.errors.AnthropicServiceException
import com.anthropic.helpers.BetaMessageAccumulator
import com.anthropic.models.beta.messages.BetaCacheControlEphemeral
import com.anthropic.models.beta.messages.BetaJsonOutputFormat
import com.anthropic.models.beta.messages.BetaMessage
import com.anthropic.models.beta.messages.BetaOutputConfig
import com.anthropic.models.beta.messages.BetaStopReason
import com.anthropic.models.beta.messages.BetaTextBlockParam
import com.anthropic.models.beta.messages.BetaThinkingConfigBetweenTools
import com.anthropic.models.beta.messages.MessageCreateParams
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.withContext
import kotlin.jvm.optionals.getOrNull

/**
 * The online tutor over Anthropic's Messages API, on the learner's own [key]. Every answer's tokens go to [usage].
 * Failures throw [TutorException]; nothing here touches a round.
 */
class TutorClient(key: String, private val model: TutorModel, private val usage: Usage) {
    private val client: AnthropicClient = AnthropicOkHttpClient.builder().apiKey(key).build()

    /** A streamed text answer (Why?, Keep talking): the text so far, growing. */
    fun stream(ask: Ask, maxTokens: Long, chat: Boolean): Flow<String> = flow {
        val accumulator = BetaMessageAccumulator.create()
        val text = StringBuilder()
        call {
            client.beta().messages().createStreaming(params(ask, maxTokens, chat, null)).use { response ->
                val events = response.stream().iterator()
                while (events.hasNext()) {
                    val event = accumulator.accumulate(events.next())
                    val delta = event.contentBlockDelta().getOrNull()?.delta()?.text()?.getOrNull()?.text()
                    if (delta != null) {
                        text.append(delta)
                        emit(text.toString())
                    }
                }
            }
        }
        finish(accumulator.message())
    }.flowOn(Dispatchers.IO)

    suspend fun judge(ask: Ask): Verdict = structured(ask, VERDICT_SCHEMA) { Replies.verdict(it) }

    suspend fun hint(ask: Ask): String = structured(ask, HINT_SCHEMA) { Replies.hint(it) }

    /** Whether the key works: one free call that lists the models. Null when it does. */
    suspend fun test(): TutorProblem? = withContext(Dispatchers.IO) {
        try {
            call { client.models().list() }
            null
        } catch (e: TutorException) {
            e.problem
        }
    }

    private suspend fun <T> structured(ask: Ask, schema: Map<String, Any>, read: (String) -> T?): T =
        withContext(Dispatchers.IO) {
            val message = call { client.beta().messages().create(params(ask, 400, false, schema)) }
            val text = finish(message)
            read(text) ?: throw TutorException(TutorProblem.OTHER)
        }

    /** Records the tokens, refuses a refusal, and gives the answer's text. */
    private fun finish(message: BetaMessage): String {
        val u = message.usage()
        runCatching { usage.add(model, Spend(u.inputTokens(), u.outputTokens(), u.cacheReadInputTokens().getOrNull() ?: 0,
            u.cacheCreationInputTokens().getOrNull() ?: 0)) }
        if (message.stopReason().getOrNull() == BetaStopReason.REFUSAL) throw TutorException(TutorProblem.REFUSED)
        return message.content().mapNotNull { it.text().getOrNull()?.text() }.joinToString("")
    }

    private fun params(ask: Ask, maxTokens: Long, chat: Boolean, schema: Map<String, Any>?): MessageCreateParams {
        val output = BetaOutputConfig.builder().effort(BetaOutputConfig.Effort.LOW)
        if (schema != null) {
            val format = BetaJsonOutputFormat.Schema.builder()
            schema.forEach { (name, value) -> format.putAdditionalProperty(name, JsonValue.from(value)) }
            output.format(BetaJsonOutputFormat.builder().schema(format.build()).build())
        }
        val builder = MessageCreateParams.builder()
            .model(model.id)
            .maxTokens(maxTokens)
            .systemOfBetaTextBlockParams(listOf(
                BetaTextBlockParam.builder().text(ask.system + "\n\n" + ask.context)
                    .cacheControl(BetaCacheControlEphemeral.builder().build()).build(),
            ))
            .addUserMessage(ask.user)
            .outputConfig(output.build())
        if (model != TutorModel.HAIKU) builder.addBeta(FALLBACK_BETA).fallbacksDefault()
        if (chat && model == TutorModel.SONNET) builder.thinking(BetaThinkingConfigBetweenTools.builder().build())
        return builder.build()
    }

    private inline fun <T> call(block: () -> T): T = try {
        block()
    } catch (e: AnthropicServiceException) {
        throw TutorException(problemOf(e.statusCode(), e.apiMessage().getOrNull(), e), e)
    } catch (e: TutorException) {
        throw e
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        throw TutorException(problemOf(null, null, e), e)
    }

    companion object {
        const val FALLBACK_BETA = "server-side-fallback-2026-07-01"

        private val VERDICT_SCHEMA = mapOf(
            "type" to "object",
            "properties" to mapOf(
                "verdict" to mapOf("type" to "string", "enum" to Replies.VERDICTS.toList()),
                "line" to mapOf("type" to "string"),
            ),
            "required" to listOf("verdict", "line"),
            "additionalProperties" to false,
        )
        private val HINT_SCHEMA = mapOf(
            "type" to "object",
            "properties" to mapOf("hint" to mapOf("type" to "string")),
            "required" to listOf("hint"),
            "additionalProperties" to false,
        )
    }
}
