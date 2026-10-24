import asyncio
import json
import logging
from typing import Any, AsyncGenerator
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
import uvicorn

app = FastAPI(title="Local LLM Mock Server for StudyPilot Phase 5")
logger = logging.getLogger("mock_llm")
logging.basicConfig(level=logging.INFO)

BITE_SIZED_STEPS = [
    {
        "title": "Network Architecture & The Layered Stack",
        "description": "Understand why networking relies on layered abstraction: OSI 7-layer vs TCP/IP 4-layer models.",
        "is_prerequisite": False,
        "estimated_minutes": 8,
    },
    {
        "title": "Transport Layer: TCP Reliability vs UDP Low-Latency",
        "description": "Compare connection-oriented TCP (three-way handshake, retransmissions) with connectionless UDP.",
        "is_prerequisite": False,
        "estimated_minutes": 10,
    },
    {
        "title": "Application Layer: HTTP/3, DNS & Client-Server Systems",
        "description": "Explore high-level protocols including domain name resolution and modern web transport over QUIC.",
        "is_prerequisite": False,
        "estimated_minutes": 8,
    },
]

VISUAL_STEPS = [
    {
        "title": "Network Topology & Physical Layer Interconnects",
        "description": "Visualize star, mesh, and bus topologies with transmission media and network interfaces.",
        "is_prerequisite": False,
        "estimated_minutes": 12,
    },
    {
        "title": "Data Link Layer & Ethernet Frame Switching",
        "description": "Understand MAC addresses, collision domains, and how switches populate MAC address tables.",
        "is_prerequisite": False,
        "estimated_minutes": 14,
    },
    {
        "title": "Network Layer: IPv4/IPv6 Addressing & Packet Routing",
        "description": "Follow the journey of an IP packet through routers, subnets, and default gateways.",
        "is_prerequisite": False,
        "estimated_minutes": 15,
    },
    {
        "title": "Transport Layer: TCP 3-Way Handshake & Flow Control",
        "description": "Trace SYN, SYN-ACK, and ACK packets alongside sliding window flow control mechanics.",
        "is_prerequisite": False,
        "estimated_minutes": 14,
    },
    {
        "title": "Application Layer: DNS Resolution & Web Delivery",
        "description": "Map out the recursive and iterative DNS query paths from client resolver to authoritative servers.",
        "is_prerequisite": False,
        "estimated_minutes": 12,
    },
]

DEEP_DIVE_STEPS = [
    {
        "title": "Network Architecture & The End-to-End Principle",
        "description": "Rigorous foundation of packet switching vs circuit switching and core edge architectural invariants.",
        "is_prerequisite": False,
        "estimated_minutes": 20,
    },
    {
        "title": "Data Link Protocols: Framing, CRC-32 & CSMA/CD",
        "description": "Mathematical models of channel utilization, cyclic redundancy checks, and link contention.",
        "is_prerequisite": False,
        "estimated_minutes": 22,
    },
    {
        "title": "Network Layer: CIDR, Subnetting & Dijkstra Routing",
        "description": "Algorithmic analysis of Link-State (OSPF Dijkstra) and Distance-Vector (BGP/RIP) path computation.",
        "is_prerequisite": False,
        "estimated_minutes": 25,
    },
    {
        "title": "Transport Dynamics: TCP Congestion Control & Sockets",
        "description": "Formal treatment of AIMD, Reno/Cubic/BBR algorithms, and the Bandwidth-Delay Product formulation.",
        "is_prerequisite": False,
        "estimated_minutes": 25,
    },
    {
        "title": "Application Protocols: QUIC, HTTP/3 & TLS 1.3 Handshake",
        "description": "Deep analysis of multiplexed streams, 0-RTT connection establishment, and cryptographic key exchange.",
        "is_prerequisite": False,
        "estimated_minutes": 22,
    },
    {
        "title": "Network Security & Zero-Trust Perimeter Defense",
        "description": "Formal analysis of IPSec encapsulations, asymmetric handshakes, and packet inspection architectures.",
        "is_prerequisite": False,
        "estimated_minutes": 20,
    },
]

def generate_tutor_explanation(mode: str, step_title: str, topic: str) -> str:
    clean_mode = mode.lower()
    if clean_mode == "bite_sized":
        return f"""### {step_title} — Rapid Concept Overview

In modern **{topic}**, communication occurs across layered abstractions where each layer solves a specific transmission challenge.

Key Principles:
- **Separation of Concerns:** Higher layers focus on user data, while lower layers manage physical bit transmission.
- **Header Encapsulation:** As data moves down the stack, headers with routing and control metadata are prepended.
- **Demultiplexing:** The receiving host inspects protocol numbers and port identifiers to route packets to the exact process.

*Core takeaway:* The layered stack ensures modularity—upgrading physical hardware does not break web applications.

### Socratic Questions
1. Why is packet encapsulation preferred over monolithic networking stacks?
2. What happens to transmission efficiency when packet header overhead exceeds payload size?"""

    elif clean_mode == "visual":
        return f"""### {step_title} — Visual Protocol Mechanics

Imagine data traveling across **{topic}** like cargo routed through automated logistics centers. Here is how information flows between nodes:

```mermaid
graph TD
    Client["Client Host (192.168.1.10)"] -->|"1. SYN (Seq=0)"| Router["Edge Router / Gateway"]
    Router -->|"2. Forward Packet"| Server["Server Host (93.184.216.34)"]
    Server -->|"3. SYN-ACK (Seq=0, Ack=1)"| Router
    Router -->|"4. Return Packet"| Client
    Client -->|"5. ACK (Seq=1, Ack=1) + HTTP GET"| Server
```

#### Protocol Flow Walkthrough
1. **Initiation:** The client creates a transmission socket and assigns a random ephemeral port.
2. **Path Discovery:** Intermediate switches and routers inspect destination IP headers and consult forwarding tables.
3. **Synchronization:** The three-way handshake establishes sequence numbers and maximum segment sizes (MSS).
4. **Data Transfer:** Application data streams reliably across the established full-duplex channel.

### Socratic Questions
1. How does the router determine the next-hop address without reading the full packet payload?
2. What visual transition in the diagram would represent a dropped packet and retransmission?"""

    else:  # Deep Dive
        return f"""### {step_title} — Comprehensive Analytical Foundations

#### 1. Mathematical Formulation & Channel Dynamics
In high-throughput **{topic}**, packet transfer dynamics are governed by the **Bandwidth-Delay Product (BDP)**:

$$\\text{BDP} = R \\times \\text{RTT}$$

Where $R$ denotes transmission link capacity (bits per second) and $\\text{RTT}$ represents the Round-Trip Time (seconds). For optimal link saturation without buffer bloat, the sender's sliding window size $W$ must satisfy:

$$W \\ge \\text{BDP} = R \\times \\text{RTT}$$

Under Little's Law, average queue occupancy $L$ is related to packet arrival rate $\\lambda$ and mean waiting time $W_q$:

$$L = \\lambda W_q$$

#### 2. System Architecture & State Machine

```mermaid
graph LR
    Closed["CLOSED"] -->|"Active Open / send SYN"| SynSent["SYN_SENT"]
    SynSent -->|"rcv SYN+ACK / send ACK"| Established["ESTABLISHED"]
    Established -->|"Close / send FIN"| FinWait1["FIN_WAIT_1"]
    FinWait1 -->|"rcv ACK"| FinWait2["FIN_WAIT_2"]
    FinWait2 -->|"rcv FIN / send ACK"| TimeWait["TIME_WAIT (2MSL)"]
    TimeWait -->|"Timeout"| Closed
```

#### 3. In-Depth Operational Mechanics
- **Congestion Control Algorithms:** Modern implementations (BBR, CUBIC) decouple congestion detection from packet loss, measuring bottleneck bandwidth and min-RTT to prevent queue buildup.
- **Checksum Verification:** 16-bit one's complement addition ensures end-to-end payload integrity across intermediate hops.
- **Fast Retransmit:** Reception of 3 duplicate ACKs triggers immediate segment retransmission without awaiting RTO expiry.

### Socratic Questions
1. Why does TCP Reno's loss-based congestion control degrade performance on high-bandwidth, high-latency satellite links?
2. How does the TIME_WAIT state of $2 \\times \\text{MSL}$ prevent cross-session segment incarnation conflicts?"""

def generate_quiz_json(step_title: str) -> dict:
    return {
        "questions": [
            {
                "index": 0,
                "question": f"Which protocol layer is primarily responsible for the functionality described in {step_title}?",
                "question_type": "multiple_choice",
                "options": [
                    "A: Transport & Network Layer (TCP/IP stack)",
                    "B: Physical layer power transmission only",
                    "C: Unregulated hardware bus systems",
                    "D: Standalone peripheral firmware"
                ],
                "correct_answer": "A: Transport & Network Layer (TCP/IP stack)",
                "correct_option": "A",
                "explanation": "Networking architecture relies on the standardized TCP/IP layered abstraction for robust packet delivery."
            },
            {
                "index": 1,
                "question": f"What is the primary operational advantage of {step_title} in distributed communication?",
                "question_type": "multiple_choice",
                "options": [
                    "A: Deterministic error detection and efficient resource multiplexing",
                    "B: Complete avoidance of packet addressing headers",
                    "C: Permanent analog signal dedication",
                    "D: Elimination of all transmission latency"
                ],
                "correct_answer": "A: Deterministic error detection and efficient resource multiplexing",
                "correct_option": "A",
                "explanation": "Multiplexing and error detection allow multiple concurrent endpoints to share physical network links reliably."
            },
            {
                "index": 2,
                "question": f"In {step_title}, how do receiving hosts verify data integrity?",
                "question_type": "multiple_choice",
                "options": [
                    "A: By computing checksums and verifying sequence acknowledgment numbers",
                    "B: By discarding all out-of-order packets immediately",
                    "C: By ignoring transmission errors completely",
                    "D: By doubling the transmission clock frequency"
                ],
                "correct_answer": "A: By computing checksums and verifying sequence acknowledgment numbers",
                "correct_option": "A",
                "explanation": "Checksums and sequence numbers guarantee that corrupted or missing packets are detected and recovered."
            }
        ]
    }

@app.post("/v1/chat/completions")
@app.post("/v1beta/openai/chat/completions")
async def chat_completions(request: Request):
    data = await request.json()
    messages = data.get("messages", [])
    stream = data.get("stream", False)
    model = data.get("model", "mock-model")

    system_text = ""
    user_text = ""
    for m in messages:
        if m.get("role") == "system":
            system_text += m.get("content", "") + " "
        elif m.get("role") == "user":
            user_text += m.get("content", "") + " "

    combined = (system_text + " " + user_text).lower()

    import re
    mode_match = re.search(r'learning\s*mode\*{0,2}:\s*([a-z_]+)', system_text, re.IGNORECASE)
    detected_mode = mode_match.group(1).lower() if mode_match else "visual"

    # Case 1: Orchestrator Plan Request
    if "orchestrator" in system_text.lower() or "create a learning plan" in user_text.lower() or "milestone step" in combined:
        if detected_mode == "bite_sized":
            steps = BITE_SIZED_STEPS
        elif detected_mode == "deep_dive":
            steps = DEEP_DIVE_STEPS
        else:
            steps = VISUAL_STEPS

        plan_content = json.dumps({
            "has_prerequisite_gap": False,
            "prerequisite_summary": None,
            "steps": steps,
        })
        return JSONResponse({
            "id": "mock-plan-1",
            "object": "chat.completion",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": plan_content},
                "finish_reason": "stop"
            }]
        })

    # Case 2: Quiz Generation Request
    if "quiz_agent" in system_text.lower() or "generate quiz questions" in user_text.lower() or "quiz" in combined:
        step_title = "Computer Networks Protocol Engineering"
        for line in user_text.splitlines():
            if "step:" in line.lower() or "title:" in line.lower():
                step_title = line.split(":", 1)[1].strip()
                break
        quiz_data = generate_quiz_json(step_title)
        return JSONResponse({
            "id": "mock-quiz-1",
            "object": "chat.completion",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": json.dumps(quiz_data)},
                "finish_reason": "stop"
            }]
        })

    # Case 3: Socratic Tutor Explanation or Follow-Up Chat
    mode = detected_mode

    # Detect step title
    step_title = "Computer Networks Architecture & Protocol Verification"
    for line in user_text.splitlines():
        if "explain this step:" in line.lower():
            step_title = line.split("explain this step:", 1)[1].strip()
            if "—" in step_title:
                step_title = step_title.split("—")[0].strip()
            break

    # If it's a follow-up student question (contains chat action or student question)
    if "rule: answer the student's question" in system_text.lower() or "follow-up" in combined:
        explanation = (
            f"That is a great question regarding **{step_title}**! In computer networks, "
            f"protocols ensure data reaches the correct destination across diverse transmission mediums. "
            f"When conditions change, adaptive flow algorithms dynamically throttle the sending rate "
            f"to match the receiver's available buffer capacity.\n\n"
            f"How do you think this adaptive behavior prevents network congestion collapses?"
        )
    else:
        explanation = generate_tutor_explanation(mode, step_title, "Computer Networks")

    if stream:
        async def event_generator() -> AsyncGenerator[str, None]:
            words = explanation.split(" ")
            # Stream in chunks of 4-6 words with slight pacing
            chunk_size = 5
            for i in range(0, len(words), chunk_size):
                chunk = " ".join(words[i:i + chunk_size])
                if i + chunk_size < len(words):
                    chunk += " "
                payload = {
                    "choices": [{
                        "delta": {"content": chunk},
                        "index": 0
                    }]
                }
                yield f"data: {json.dumps(payload)}\n\n"
                await asyncio.sleep(0.01)

            yield "data: [DONE]\n\n"

        return StreamingResponse(event_generator(), media_type="text/event-stream")
    else:
        return JSONResponse({
            "id": "mock-chat-1",
            "object": "chat.completion",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": explanation},
                "finish_reason": "stop"
            }]
        })

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
