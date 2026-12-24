package dev.surasura.piyo.tutor

import org.junit.Assert.assertEquals
import org.junit.Test
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException

class ProblemsTest {
    @Test fun anyFailureGivesAProblemNotACrash() {
        assertEquals(TutorProblem.BAD_KEY, problemFor(TutorException(TutorProblem.BAD_KEY)))
        assertEquals(TutorProblem.OTHER, problemFor(IllegalStateException("the stream ended early")))
    }

    @Test fun aRefusedKeyIsABadKey() {
        assertEquals(TutorProblem.BAD_KEY, problemOf(401, null, null))
        assertEquals(TutorProblem.BAD_KEY, problemOf(403, null, null))
    }

    @Test fun tooManyRequestsIsRateLimited() = assertEquals(TutorProblem.RATE_LIMITED, problemOf(429, null, null))

    @Test fun noCreditIsNoCredit() = assertEquals(TutorProblem.NO_CREDIT,
        problemOf(400, """{"error":{"message":"Your credit balance is too low to access the API."}}""", null))

    @Test fun anotherBadRequestIsOther() = assertEquals(TutorProblem.OTHER, problemOf(400, "{}", null))

    @Test fun noNetworkIsNoNetwork() {
        assertEquals(TutorProblem.NO_NETWORK, problemOf(null, null, UnknownHostException("api.anthropic.com")))
        assertEquals(TutorProblem.NO_NETWORK, problemOf(null, null, ConnectException()))
        assertEquals(TutorProblem.NO_NETWORK, problemOf(null, null, SocketTimeoutException()))
        assertEquals(TutorProblem.NO_NETWORK, problemOf(null, null, RuntimeException(UnknownHostException())))
    }

    @Test fun overloadedIsOther() = assertEquals(TutorProblem.OTHER, problemOf(529, null, null))
}
