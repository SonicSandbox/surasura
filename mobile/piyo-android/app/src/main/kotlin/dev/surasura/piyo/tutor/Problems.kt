package dev.surasura.piyo.tutor

import dev.surasura.piyo.R
import java.io.IOException
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException

/** Why the tutor couldn't answer, in the words the learner sees. A round always goes on without it. */
enum class TutorProblem(val text: Int) {
    NO_NETWORK(R.string.tutor_no_network),
    BAD_KEY(R.string.tutor_bad_key),
    NO_CREDIT(R.string.tutor_no_credit),
    RATE_LIMITED(R.string.tutor_rate_limited),
    REFUSED(R.string.tutor_refused),
    OTHER(R.string.tutor_other),
}

class TutorException(val problem: TutorProblem, cause: Throwable? = null) : Exception(problem.name, cause)

/** The problem to show for any failure of a tutor call: never a crash. */
fun problemFor(e: Exception): TutorProblem = (e as? TutorException)?.problem ?: TutorProblem.OTHER

/** The problem for an HTTP [status] with its [body], or for a failure [e] before any answer came. */
fun problemOf(status: Int?, body: String?, e: Throwable?): TutorProblem {
    if (status != null) return when {
        status == 401 || status == 403 -> TutorProblem.BAD_KEY
        status == 429 -> TutorProblem.RATE_LIMITED
        status == 400 && body?.contains("credit balance", ignoreCase = true) == true -> TutorProblem.NO_CREDIT
        else -> TutorProblem.OTHER
    }
    var cause = e
    while (cause != null) {
        if (cause is UnknownHostException || cause is ConnectException || cause is SocketTimeoutException) {
            return TutorProblem.NO_NETWORK
        }
        if (cause is IOException && cause.cause == null) return TutorProblem.NO_NETWORK
        cause = cause.cause
    }
    return TutorProblem.OTHER
}
