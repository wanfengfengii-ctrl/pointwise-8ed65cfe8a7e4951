def send_adjustment(gateway, intent):
    parameters = intent.parameters
    return gateway.apply_adjustment(
        intent.lamp, intent.request_id, parameters['adjustment_id'], parameters['delta'],
    )


def send_withdrawal(gateway, intent):
    return gateway.apply_withdrawal(intent.lamp, intent.request_id, intent.parameters['adjustment_id'])


def fetch_execution(gateway, intent):
    return gateway.get_receipt(intent.request_id)
